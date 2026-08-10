from pathlib import Path
import tempfile

from PIL import Image, ImageDraw

from farmer.ui_kit import extract_ui_kit


root = Path(tempfile.mkdtemp(prefix="assetfarmer-ui-kit-test-"))
sheet = root / "sheet.png"
image = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
draw.rectangle((5, 5, 54, 54), fill=(20, 120, 140, 255))
draw.rectangle((75, 10, 99, 34), fill=(220, 170, 40, 255))
image.save(sheet)

report = extract_ui_kit(sheet, root / "kit", ["large", "small"])
assert report["pass"] is True
assert [asset["name"] for asset in report["assets"]] == ["large", "small"]
assert Image.open(root / "kit" / "large.png").size == (50, 50)
assert Image.open(root / "kit" / "small.png").size == (25, 25)

before = (root / "kit" / "manifest.json").read_bytes()
try:
    extract_ui_kit(sheet, root / "kit", ["wrong-count"])
    raise AssertionError("component-count mismatch should fail")
except ValueError:
    pass
assert (root / "kit" / "manifest.json").read_bytes() == before

print("test_ui_kit OK")
