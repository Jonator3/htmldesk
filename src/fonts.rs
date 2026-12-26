//! Fonts: Noto Sans and Noto Sans Mono are bundled (SIL Open Font License, see
//! `src/assets/fonts/NOTO-COPYRIGHT.txt`), so every machine shows the same text. System fonts
//! stay available for the scripts and symbols Noto Sans does not cover.

use std::sync::Arc;

use blitz_dom::{BULLET_FONT, FontContext};
use parley::fontique::{Blob, Collection, CollectionOptions, FamilyId, GenericFamily, SourceCache};

const SANS: &[&[u8]] = &[
    include_bytes!("assets/fonts/NotoSans-Regular.ttf"),
    include_bytes!("assets/fonts/NotoSans-Bold.ttf"),
    include_bytes!("assets/fonts/NotoSans-Italic.ttf"),
    include_bytes!("assets/fonts/NotoSans-BoldItalic.ttf"),
];
const MONO: &[&[u8]] = &[
    include_bytes!("assets/fonts/NotoSansMono-Regular.ttf"),
    include_bytes!("assets/fonts/NotoSansMono-Bold.ttf"),
];

fn register(collection: &mut Collection, fonts: &[&'static [u8]]) -> Vec<FamilyId> {
    let mut ids = Vec::new();
    for data in fonts {
        for (id, _) in collection.register_fonts(Blob::new(Arc::new(*data) as _), None) {
            if !ids.contains(&id) {
                ids.push(id);
            }
        }
    }
    ids
}

/// A font context with the bundled fonts as the defaults for `sans-serif`, `system-ui` and
/// `monospace`.
/// With `system_fonts` off (headless mode) only the bundled fonts exist, so layout and
/// screenshots are the same on every machine.
pub fn font_context(system_fonts: bool) -> FontContext {
    let mut collection = Collection::new(CollectionOptions {
        shared: false,
        system_fonts,
    });
    collection.register_fonts(Blob::new(Arc::new(BULLET_FONT) as _), None);
    let sans = register(&mut collection, SANS);
    let mono = register(&mut collection, MONO);
    for generic in [GenericFamily::SansSerif, GenericFamily::SystemUi] {
        collection.set_generic_families(generic, sans.iter().copied());
    }
    collection.set_generic_families(GenericFamily::Monospace, mono.iter().copied());
    // SVG text without a font asks for `serif`, which is empty without system fonts
    if collection.generic_families(GenericFamily::Serif).next().is_none() {
        collection.set_generic_families(GenericFamily::Serif, sans.iter().copied());
    }
    FontContext {
        collection,
        source_cache: SourceCache::new_shared(),
    }
}
