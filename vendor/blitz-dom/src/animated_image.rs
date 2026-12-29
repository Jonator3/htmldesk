//! htmldesk patch: moving GIFs. Blitz showed their first picture only.

use std::io::Cursor;
use std::sync::Arc;
use std::time::Duration;

use blitz_traits::node_id::NodeId;
use blitz_traits::time::Timestamp;
use image::AnimationDecoder;
use image::codecs::gif::GifDecoder;
use linebender_resource_handle::Blob;

use crate::node::{ImageData, RasterImageData, SpecialElementData};
use crate::{BaseDocument, traversal::TreeTraverser};

/// Delays this short are a sign of a broken file; browsers slow those down too.
const SHORTEST_DELAY: Duration = Duration::from_millis(20);
const FALLBACK_DELAY: Duration = Duration::from_millis(100);
/// Decoded pictures are kept in memory: beyond this a GIF stays still.
const MAX_BYTES: usize = 128 * 1024 * 1024;

#[derive(Debug, PartialEq)]
pub struct Frames {
    pictures: Vec<(Blob<u8>, Duration)>,
    length: Duration,
}

impl Frames {
    fn at(&self, time: Duration) -> (&Blob<u8>, Duration) {
        let mut left = Duration::from_nanos((time.as_nanos() % self.length.as_nanos()) as u64);
        for (picture, delay) in &self.pictures {
            if left < *delay {
                return (picture, *delay - left);
            }
            left -= *delay;
        }
        (&self.pictures[0].0, self.pictures[0].1)
    }
}

/// The frames of a GIF that has more than one.
pub(crate) fn decode(bytes: &[u8]) -> Option<RasterImageData> {
    if !bytes.starts_with(b"GIF8") {
        return None;
    }
    let decoder = GifDecoder::new(Cursor::new(bytes)).ok()?;
    let mut pictures = Vec::new();
    let mut size = (0, 0);
    let mut used = 0;
    for frame in decoder.into_frames() {
        let frame = frame.ok()?;
        let mut delay = Duration::from(frame.delay());
        if delay < SHORTEST_DELAY {
            delay = FALLBACK_DELAY;
        }
        let buffer = frame.into_buffer();
        size = buffer.dimensions();
        let data = buffer.into_raw();
        used += data.len();
        if used > MAX_BYTES {
            return None;
        }
        pictures.push((Blob::new(Arc::new(data)), delay));
    }
    if pictures.len() < 2 {
        return None;
    }
    let length = pictures.iter().map(|(_, delay)| *delay).sum();
    Some(RasterImageData {
        width: size.0,
        height: size.1,
        data: pictures[0].0.clone(),
        frames: Some(Arc::new(Frames { pictures, length })),
        started: None,
    })
}

impl BaseDocument {
    /// Show the frame that is due in every moving picture that can be seen, and ask for the
    /// next frame. A picture out of sight costs nothing.
    pub(crate) fn advance_animated_images(&mut self) {
        if !self.has_animated_images {
            return;
        }
        let now = self.frame_time();
        let images: Vec<NodeId> = TreeTraverser::new_with_root(self, self.root_element().id)
            .filter(|&id| self.animated_image(id).is_some() && self.is_in_view(id))
            .collect();
        let mut next: Option<Duration> = None;
        for id in images {
            let Some(element) = self.nodes[id].element_data_mut() else {
                continue;
            };
            let SpecialElementData::Image(image) = &mut element.special_data else {
                continue;
            };
            let ImageData::Raster(raster) = &mut **image else {
                continue;
            };
            let Some(frames) = raster.frames.clone() else {
                continue;
            };
            let started = *raster.started.get_or_insert(now);
            let (picture, wait) = frames.at(now.saturating_duration_since(started));
            raster.data = picture.clone();
            next = Some(next.map_or(wait, |n| n.min(wait)));
        }
        if let Some(wait) = next {
            self.redraw_after(wait);
        }
    }

    fn animated_image(&self, node_id: NodeId) -> Option<&RasterImageData> {
        match &self.nodes[node_id].element_data()?.special_data {
            SpecialElementData::Image(image) => match &**image {
                ImageData::Raster(raster) if raster.frames.is_some() => Some(raster),
                _ => None,
            },
            _ => None,
        }
    }

    fn is_in_view(&self, node_id: NodeId) -> bool {
        let (width, height) = self.viewport.window_size;
        let scale = self.viewport.scale() as f64;
        self.get_client_bounding_rect(node_id).is_some_and(|r| {
            r.width > 0.0
                && r.height > 0.0
                && r.x < width as f64 / scale
                && r.y < height as f64 / scale
                && r.x + r.width > 0.0
                && r.y + r.height > 0.0
        })
    }

    /// Ask for a frame when nothing else would cause one.
    fn redraw_after(&mut self, wait: Duration) {
        let due: Timestamp = self.frame_time() + wait;
        if self.image_wake > self.frame_time() && self.image_wake <= due {
            return;
        }
        self.image_wake = due;
        let shell = self.shell_provider.clone();
        std::thread::spawn(move || {
            std::thread::sleep(wait);
            shell.request_redraw();
        });
    }
}
