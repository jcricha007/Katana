"""Packaged theme-aware KATANA artwork; image lifetime belongs to the widget."""
from importlib.resources import files
from tkinter import ttk

from PIL import Image, ImageTk


class BrandLabel(ttk.Label):
    """Compact wordmark that updates with the application's appearance."""

    def __init__(self, master):
        super().__init__(master, text="KATANA", style="Title.TLabel")
        self._images = {}
        self.update_brand(getattr(self._root(), "katana_theme", "dark"))

    def update_brand(self, mode):
        if mode not in ("light", "dark"):
            raise ValueError("Choose light or dark mode.")
        if mode not in self._images:
            asset = files("katana_app").joinpath("assets", f"katana-{mode}.png")
            with asset.open("rb") as stream, Image.open(stream) as original:
                # Both source artworks share the approved 2172 x 724 composition.
                # Trim presentation margins for a readable, compact toolbar mark.
                image = original.crop((45, 190, 2070, 605)).convert("RGBA")
                image.thumbnail((244, 50), Image.Resampling.LANCZOS)
                self._images[mode] = ImageTk.PhotoImage(image, master=self)
        self.configure(image=self._images[mode], text="")

