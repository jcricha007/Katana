# KATANA identity

The identity combines the angular KATANA wordmark with a long katana underline and crimson fabric flowing from its handle. The light artwork uses a black wordmark and blade; the dark counterpart uses pale lettering and blade with the same red fabric.

Assets live in `katana_app/assets/katana-light.png` and `katana_app/assets/katana-dark.png`. These application variants were generated from the approved artwork as a reference; the original chat image could not be downloaded during integration. The light asset is transparent; the dark asset has a charcoal field.

`BrandLabel` loads these packaged resources once per theme and retains Tk image references. The header swaps artwork immediately when the user changes appearance. Source images retain presentation margins; the header crops those margins and scales the mark without distorting its aspect ratio.

Crimson selections, tabs, progress indicators, and wireframe accents accompany neutral workbench surfaces. Light and dark modes use different accent luminance for legibility. Appearance changes do not modify the design, pending inputs, or camera.

The Python wheel includes PNG assets through package data. The Windows build collects that package data explicitly.

