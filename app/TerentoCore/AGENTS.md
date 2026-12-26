# Rules for the macOS app

These rules add to the root [`AGENTS.md`](../../AGENTS.md) for the app core, its tests and
resources. [README.md](README.md) describes the behavior.

## Product shape

- The sidebar has the device, `Install maps` and `Manage maps`. Keep this structure, the
  calm layout and the light appearance (`.preferredColorScheme(.light)`).
- Normal screens speak about results. MTP, USB and file terms belong in diagnostics.
- A visual change does not change state, actions, ownership, confirmations, transport,
  telemetry consent or API contracts. Keep property wrappers, bindings, focus, tasks and
  lifecycle timing.
- A new navigation, main workflow, brand color, font, dark mode or confirmation rule is a
  separate task with its own review.

## Design

- Values come from `brand/DESIGN_TOKENS.json` through `TerentoColors` and the existing
  components. Do not add local colors or fonts. Warm Stone is never a main button color.
- Text uses the `TerentoTypography` roles only: `pageTitle` 42, `deviceName` 28, `lede` 19,
  `rowTitle` 16, `meta` 14, `caption` 12. A role can change weight, never size.
  `run-app-typography-tests.sh` checks this.
- Buttons use `TerentoButtonStyle` (44 pt on pages, 40 pt in dialogs). Cards use
  `.terentoCard()`. Do not restyle them where they are used.
- Map rows: title, then metadata, then a third line only for a warning or a block. A row that
  cannot be selected uses the secondary text color, not opacity, and gives its reason.
- A status has text and an icon, not only color. Keep VoiceOver labels, keyboard focus and
  reduced motion.

## Popups

A sheet or alert is only for an error or a confirmation. Results, information, waiting,
offers and sharing questions belong on the page. The allowed popups are listed in
`Tests/run-app-dialog-standard-contract-tests.sh`, which fails on any other.

## Content checks

Removal and update can use the recorded proof (32 regions and the SHA-256) of the manifest
entry. Keep these rules:

- The method is chosen from the local record before the device is read, and never switched.
  A mismatch of regions blocks like a mismatch of the full SHA-256.
- An entry without a valid proof, an external map and a legacy entry need the full read.
- A proof is recorded only by an installation, or by ownership recovery from a complete read
  whose SHA-256 matches the record.
- The new map of an update is verified before the old map is touched.
- The check after a write is repeated at most once, in a new session, for the same regions:
  after a sample that could not be read, or after an object that was not found. A mismatch is
  never repeated. A repeat adds no write and no delete.
- Changes here need `run-native-removal-proof-tests.sh`, `run-native-fast-update-tests.sh`,
  `run-native-map-profile-contract-tests.sh` and a check on a real device.

## Versions and local builds

- Change version labels, build numbers, screenshots and icons only in a release task.
- A local test build has a label that ends in `-local`. Its events are stored as test data.
  Never distribute it.

## Documentation

A change that a user can see updates [README.md](README.md) in the same pull request. It also
updates the root `README.md`, the website and `RELEASE_NOTES.md` when they describe it.
