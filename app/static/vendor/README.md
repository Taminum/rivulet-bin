# Vendored frontend assets

All frontend libraries and fonts are served locally from this directory; the
application does not load any CDN or third-party runtime resources.

| Component | Version | License | License file |
| --- | --- | --- | --- |
| CodeMirror | 5 (minified bundle + addons/modes) | MIT | `codemirror/LICENSE.txt` |
| marked | 15.0.7 (bundle removed; server-side Markdown only) | MIT | `marked/LICENSE.md` |
| Inter | 4.x woff2 subsets (400/500/600/700) | SIL Open Font License 1.1 | `inter/LICENSE.txt` |
| DejaVu Sans | TTF used for PDF export | Bitstream Vera / DejaVu (public domain additions) | `dejavu/LICENSE.txt` |

The project itself is licensed under the GNU Affero General Public License v3.0
(AGPL-3.0); see the LICENSE file at the repository root. Vendored components keep
their own licenses listed above.
