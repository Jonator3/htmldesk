# Changelog

## [0.7.0](https://github.com/Jonator3/htmldesk/compare/v0.6.0...v0.7.0) (2026-12-29)


### Features

* add select, slider, bars, tooltips, captions and moving GIFs ([#20](https://github.com/Jonator3/htmldesk/issues/20)) ([fdc415c](https://github.com/Jonator3/htmldesk/commit/fdc415c3fa72224a3426d23a8886d0c69df4b534))


### Bug Fixes

* keep selected text readable in the dark theme ([fdc415c](https://github.com/Jonator3/htmldesk/commit/fdc415c3fa72224a3426d23a8886d0c69df4b534))

## [0.6.0](https://github.com/Jonator3/htmldesk/compare/v0.5.3...v0.6.0) (2026-12-28)


### Features

* `set_markdown(source_lines=True)`, `Element.select_text()` and "Go to source" in the markdown example ([a00583b](https://github.com/Jonator3/htmldesk/commit/a00583b9a0f61946fd2e7f19b8cb3c2bb2b70f4f))
* **forms:** `required`, `min` and `max` now block SUBMIT and send the new INVALID event (`novalidate` switches this off) ([a00583b](https://github.com/Jonator3/htmldesk/commit/a00583b9a0f61946fd2e7f19b8cb3c2bb2b70f4f))
* **forms:** readonly, maxlength, number fields and disabled fieldsets ([#18](https://github.com/Jonator3/htmldesk/issues/18)) ([a00583b](https://github.com/Jonator3/htmldesk/commit/a00583b9a0f61946fd2e7f19b8cb3c2bb2b70f4f))
* show `placeholder` and the `alt` text of missing pictures ([a00583b](https://github.com/Jonator3/htmldesk/commit/a00583b9a0f61946fd2e7f19b8cb3c2bb2b70f4f))

## [0.5.3](https://github.com/Jonator3/htmldesk/compare/v0.5.2...v0.5.3) (2026-12-28)


### Bug Fixes

* clicks and the wheel no longer reach clipped scroll content ([#15](https://github.com/Jonator3/htmldesk/issues/15)) ([52ca12d](https://github.com/Jonator3/htmldesk/commit/52ca12d8ac265d03d329631351a713d523fe3d22))
* get_bounding_client_rect() of a scrolled element no longer moves with its own scroll offset ([52ca12d](https://github.com/Jonator3/htmldesk/commit/52ca12d8ac265d03d329631351a713d523fe3d22))
* setting inner_text or text_content to "" no longer keeps the old text or crashes ([52ca12d](https://github.com/Jonator3/htmldesk/commit/52ca12d8ac265d03d329631351a713d523fe3d22))

## [0.5.2](https://github.com/Jonator3/htmldesk/compare/v0.5.1...v0.5.2) (2026-12-26)


### Bug Fixes

* autofocus works ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))
* draw latin, roman, greek and leading-zero list numbers ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))
* draw SVG text that has no font ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))
* Enter and Space operate buttons, links, summaries, checkboxes and radios ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))
* hide loose text in a closed &lt;details&gt; ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))
* label reset and submit buttons that have no value ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))
* limit CSS animations to 60 frames per second ([#13](https://github.com/Jonator3/htmldesk/issues/13)) ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))
* send RESIZE events for elements and windows, with width and height ([1e1410f](https://github.com/Jonator3/htmldesk/commit/1e1410f8c04405569b4fbb2d11dfeb0df770e509))

## [0.5.1](https://github.com/Jonator3/htmldesk/compare/v0.5.0...v0.5.1) (2026-12-23)


### Bug Fixes

* add missing third-party licence texts ([e8bc3f6](https://github.com/Jonator3/htmldesk/commit/e8bc3f64585c119d9e324483efffc1efc8d57fbf))
* use the system's sound library instead of bundling one ([9048e03](https://github.com/Jonator3/htmldesk/commit/9048e034102deaf0f09f348f11562d5b6e7784dd))

## [0.5.0](https://github.com/Jonator3/htmldesk/compare/v0.4.0...v0.5.0) (2026-12-23)


### Features

* add desktop notifications ([abd499d](https://github.com/Jonator3/htmldesk/commit/abd499d4a15806eeec1c157bf8dd1d595b89e0d3))

## [0.4.0](https://github.com/Jonator3/htmldesk/compare/v0.3.0...v0.4.0) (2026-12-23)


### Features

* add a system tray icon with a menu ([20a3d88](https://github.com/Jonator3/htmldesk/commit/20a3d8848b530f102e30f48f43aefea57cac907c))

## [0.3.0](https://github.com/Jonator3/htmldesk/compare/v0.2.0...v0.3.0) (2026-12-23)


### Features

* add default icons and show them in dialogs ([#7](https://github.com/Jonator3/htmldesk/issues/7)) ([6a48f3c](https://github.com/Jonator3/htmldesk/commit/6a48f3c0a4b92651b50d9f6792170b7a47030ee1))

## [0.2.0](https://github.com/Jonator3/htmldesk/compare/v0.1.0...v0.2.0) (2026-12-22)


### Features

* add headless testing with simulated input ([e5e1d49](https://github.com/Jonator3/htmldesk/commit/e5e1d49e3e40974805da7c0422ebb77f06282b4c))


### Bug Fixes

* ignore an external image whose preview was redrawn while it loaded ([954fa83](https://github.com/Jonator3/htmldesk/commit/954fa83e7c4e740dadbc5fc0ffa448bb989c516d))

## [0.1.0](https://github.com/Jonator3/htmldesk/compare/v0.0.4...v0.1.0) (2026-12-20)


### Features

* add wheel deltas to the event data ([e74188a](https://github.com/Jonator3/htmldesk/commit/e74188afa02ae8f4b17a8ddf9514f51cd5a7dc8f))

## [0.0.4](https://github.com/Jonator3/htmldesk/compare/v0.0.3...v0.0.4) (2026-12-20)


### Bug Fixes

* make the icon test independent of Pillow ([9026488](https://github.com/Jonator3/htmldesk/commit/90264887373a893a74284aeec6c76ff44d4248d3))

## [0.0.3](https://github.com/Jonator3/htmldesk/compare/v0.0.2...v0.0.3) (2026-12-20)


### Bug Fixes

* complete the type information of the package ([6190fd2](https://github.com/Jonator3/htmldesk/commit/6190fd28f754be3b2100f69ac24892105ec5af13))

## [0.0.2](https://github.com/Jonator3/htmldesk/compare/v0.0.1...v0.0.2) (2026-12-20)


### Bug Fixes

* point README links to GitHub and add project URLs ([bfc6b78](https://github.com/Jonator3/htmldesk/commit/bfc6b78b70b23863873254d4a1ad760989852429))
