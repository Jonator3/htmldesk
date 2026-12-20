//! A renderer that starts on Vulkan and switches to the CPU renderer when Vulkan cannot be
//! set up (no driver, no adapter, no usable window surface, device creation fails).
//!
//! On native targets the Vulkan renderer does all its set-up inside `resume()`, and reports
//! failure by panicking. So `resume()` is run under `catch_unwind`; on a panic this renderer
//! becomes a CPU renderer, once, for the rest of the process.

use std::any::Any;
use std::cell::RefCell;
use std::marker::PhantomData;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::rc::Rc;
use std::sync::Arc;
use std::sync::atomic::{AtomicU8, Ordering};

use anyrender::{
    AntiAliasing, BoxShadowKind, Filter, Glyph, GlyphPixelSnap, MaskMode, NonUniformRoundedRect,
    NormalizedCoord, PaintRef, PaintScene, RenderContext, ResourceId, WindowRenderer,
};
use anyrender::{RegisterResourceError, WindowHandle};
use anyrender_vello::VelloWindowRenderer;
use anyrender_vello_cpu::VelloCpuWindowRenderer;
use kurbo::{Affine, Shape, Stroke, Vec2};
use peniko::{BlendMode, Color, Fill, FontData, StyleRef};

const NONE: u8 = 0;
const VULKAN: u8 = 1;
const CPU: u8 = 2;
static ACTIVE: AtomicU8 = AtomicU8::new(NONE);

/// Which renderer is drawing right now: `"vulkan"`, `"cpu"` or `None` (before the first window).
pub fn active() -> Option<&'static str> {
    match ACTIVE.load(Ordering::Relaxed) {
        VULKAN => Some("vulkan"),
        CPU => Some("cpu"),
        _ => None,
    }
}

pub fn set_active(name: &str) {
    ACTIVE.store(if name == "vulkan" { VULKAN } else { CPU }, Ordering::Relaxed);
}

enum Inner {
    Vulkan(VelloWindowRenderer),
    Cpu(VelloCpuWindowRenderer),
}

pub struct AutoRenderer {
    inner: Inner,
    /// Set to true once Vulkan failed, so the notice is printed once and Vulkan is not retried.
    fell_back: bool,
}

fn panic_text(payload: &Box<dyn Any + Send>) -> String {
    if let Some(s) = payload.downcast_ref::<&str>() {
        (*s).to_string()
    } else if let Some(s) = payload.downcast_ref::<String>() {
        s.clone()
    } else {
        "unknown error".to_string()
    }
}

/// Run `f`; a panic inside it is returned as its message, without the default panic printout.
fn quietly<T>(f: impl FnOnce() -> T) -> Result<T, String> {
    let hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(|_| {}));
    let result = catch_unwind(AssertUnwindSafe(f));
    std::panic::set_hook(hook);
    result.map_err(|payload| panic_text(&payload))
}

impl AutoRenderer {
    pub fn new(make_vulkan: fn() -> VelloWindowRenderer) -> Self {
        match quietly(make_vulkan) {
            Ok(renderer) => Self { inner: Inner::Vulkan(renderer), fell_back: false },
            Err(why) => {
                eprintln!("[htmldesk] Vulkan is not available ({why}); using the CPU renderer");
                set_active("cpu");
                Self { inner: Inner::Cpu(VelloCpuWindowRenderer::new()), fell_back: true }
            }
        }
    }
}

macro_rules! delegate {
    ($self:expr, $r:ident => $body:expr) => {
        match $self {
            Inner::Vulkan($r) => $body,
            Inner::Cpu($r) => $body,
        }
    };
}

impl RenderContext for AutoRenderer {
    fn try_register_custom_resource(
        &mut self,
        resource: Box<dyn Any>,
    ) -> Result<ResourceId, RegisterResourceError> {
        delegate!(&mut self.inner, r => r.try_register_custom_resource(resource))
    }
    fn unregister_resource(&mut self, resource_id: ResourceId) {
        delegate!(&mut self.inner, r => r.unregister_resource(resource_id))
    }
    fn renderer_specific_context(&self) -> Option<Box<dyn Any>> {
        delegate!(&self.inner, r => r.renderer_specific_context())
    }
}

impl WindowRenderer for AutoRenderer {
    type ScenePainter<'a> = Painter<'a>;

    fn resume<F: FnOnce() + 'static>(
        &mut self,
        window: Arc<dyn WindowHandle>,
        width: u32,
        height: u32,
        on_ready: F,
    ) {
        // `on_ready` must survive a failed Vulkan attempt, so it waits in a shared slot.
        let slot: Rc<RefCell<Option<F>>> = Rc::new(RefCell::new(Some(on_ready)));
        if let Inner::Vulkan(vulkan) = &mut self.inner {
            let for_vulkan = slot.clone();
            let result = quietly(|| {
                vulkan.resume(window.clone(), width, height, move || {
                    if let Some(f) = for_vulkan.borrow_mut().take() {
                        f();
                    }
                })
            });
            match result {
                Ok(()) => {
                    set_active("vulkan");
                    return;
                }
                Err(why) => {
                    eprintln!("[htmldesk] Vulkan failed ({why}); switching to the CPU renderer");
                    self.inner = Inner::Cpu(VelloCpuWindowRenderer::new());
                    self.fell_back = true;
                    set_active("cpu");
                }
            }
        }
        if let Inner::Cpu(cpu) = &mut self.inner {
            set_active("cpu");
            cpu.resume(window, width, height, move || {
                if let Some(f) = slot.borrow_mut().take() {
                    f();
                }
            });
        }
    }

    fn complete_resume(&mut self) -> bool {
        delegate!(&mut self.inner, r => r.complete_resume())
    }
    fn suspend(&mut self) {
        delegate!(&mut self.inner, r => r.suspend())
    }
    fn is_active(&self) -> bool {
        delegate!(&self.inner, r => r.is_active())
    }
    fn is_pending(&self) -> bool {
        delegate!(&self.inner, r => r.is_pending())
    }
    fn set_size(&mut self, width: u32, height: u32) {
        delegate!(&mut self.inner, r => r.set_size(width, height))
    }
    fn render<F: FnOnce(&mut Self::ScenePainter<'_>)>(&mut self, draw_fn: F) {
        match &mut self.inner {
            Inner::Vulkan(r) => r.render(|p| {
                // SAFETY: the painter only lives inside this closure, while `p` is valid.
                let raw = unsafe { std::mem::transmute::<&mut _, *mut _>(p) };
                let mut painter = Painter::Vulkan(raw, PhantomData);
                draw_fn(&mut painter)
            }),
            Inner::Cpu(r) => r.render(|p| {
                // SAFETY: as above.
                let raw = unsafe { std::mem::transmute::<&mut _, *mut _>(p) };
                let mut painter = Painter::Cpu(raw, PhantomData);
                draw_fn(&mut painter)
            }),
        }
    }
}

/// The painter of whichever renderer is active; forwards every call.
///
/// The renderers hand out painters with their own lifetimes, which cannot be named in one
/// type, so the painter is kept as a raw pointer that is valid for the whole `render` call.
pub enum Painter<'a> {
    Vulkan(*mut <VelloWindowRenderer as WindowRenderer>::ScenePainter<'static>, PhantomData<&'a mut ()>),
    Cpu(*mut <VelloCpuWindowRenderer as WindowRenderer>::ScenePainter<'static>, PhantomData<&'a mut ()>),
}

macro_rules! paint {
    ($self:expr, $p:ident => $body:expr) => {
        match $self {
            // SAFETY: the pointer is valid while the `Painter` exists (see `render`).
            Painter::Vulkan(ptr, _) => {
                let $p = unsafe { &mut **ptr };
                $body
            }
            Painter::Cpu(ptr, _) => {
                let $p = unsafe { &mut **ptr };
                $body
            }
        }
    };
}

impl RenderContext for Painter<'_> {
    fn try_register_custom_resource(
        &mut self,
        resource: Box<dyn Any>,
    ) -> Result<ResourceId, RegisterResourceError> {
        paint!(self, p => p.try_register_custom_resource(resource))
    }
    fn unregister_resource(&mut self, resource_id: ResourceId) {
        paint!(self, p => p.unregister_resource(resource_id))
    }
    fn renderer_specific_context(&self) -> Option<Box<dyn Any>> {
        paint!(self, p => p.renderer_specific_context())
    }
}

impl PaintScene for Painter<'_> {
    fn reset(&mut self) {
        paint!(self, p => p.reset())
    }

    fn push_layer(
        &mut self,
        fill: Fill,
        blend: impl Into<BlendMode>,
        alpha: f32,
        transform: Affine,
        clip: &impl Shape,
        filter: Option<Arc<Filter>>,
        backdrop_filter: Option<Arc<Filter>>,
    ) {
        paint!(self, p => p.push_layer(fill, blend, alpha, transform, clip, filter, backdrop_filter))
    }

    fn push_clip_layer(&mut self, fill: Fill, transform: Affine, clip: &impl Shape) {
        paint!(self, p => p.push_clip_layer(fill, transform, clip))
    }

    fn push_mask_layer(&mut self, fill: Fill, mode: MaskMode, transform: Affine, clip: &impl Shape) {
        paint!(self, p => p.push_mask_layer(fill, mode, transform, clip))
    }

    fn pop_layer(&mut self) {
        paint!(self, p => p.pop_layer())
    }

    fn stroke<'a>(
        &mut self,
        style: &Stroke,
        transform: Affine,
        brush: impl Into<PaintRef<'a>>,
        brush_transform: Option<Affine>,
        shape: &impl Shape,
        anti_aliasing: AntiAliasing,
    ) {
        paint!(self, p => p.stroke(style, transform, brush, brush_transform, shape, anti_aliasing))
    }

    fn fill<'a>(
        &mut self,
        style: Fill,
        transform: Affine,
        brush: impl Into<PaintRef<'a>>,
        brush_transform: Option<Affine>,
        shape: &impl Shape,
        anti_aliasing: AntiAliasing,
    ) {
        paint!(self, p => p.fill(style, transform, brush, brush_transform, shape, anti_aliasing))
    }

    fn draw_glyphs<'a, 's: 'a>(
        &'s mut self,
        font: &'a FontData,
        font_size: f32,
        pixel_snap: GlyphPixelSnap,
        normalized_coords: &'a [NormalizedCoord],
        embolden: Vec2,
        style: impl Into<StyleRef<'a>>,
        brush: impl Into<PaintRef<'a>>,
        brush_alpha: f32,
        transform: Affine,
        glyph_transform: Option<Affine>,
        glyphs: impl Iterator<Item = Glyph> + Clone,
        anti_aliasing: AntiAliasing,
    ) {
        paint!(self, p => p.draw_glyphs(
            font, font_size, pixel_snap, normalized_coords, embolden, style, brush,
            brush_alpha, transform, glyph_transform, glyphs, anti_aliasing
        ))
    }

    fn draw_box_shadow(
        &mut self,
        transform: Affine,
        box_shape: &NonUniformRoundedRect,
        offset: Vec2,
        spread: f64,
        std_dev: f64,
        color: Color,
        kind: BoxShadowKind,
    ) {
        paint!(self, p => p.draw_box_shadow(transform, box_shape, offset, spread, std_dev, color, kind))
    }
}
