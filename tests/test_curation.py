"""P3 review page + curation: review.html per run, apply-curation drops
rejected frames and repacks, guardrails on bad curation files."""

from _helpers import REPO, rgba_object  # noqa: F401

import json
import tempfile
from pathlib import Path

from farmer.pack import pack
from farmer.qa import apply_curation, contact_sheet, gif_preview, write_review_page

with tempfile.TemporaryDirectory() as tmp:
    run = Path(tmp)
    frames = [rgba_object(100, 160, body=(80 + 30 * i, 120, 90)) for i in range(4)]
    manifest = pack(frames, run, name="probe", fps=8.0)
    contact_sheet(frames, run / "contact-sheet.png")
    gif_preview(frames, run / "preview.gif")

    page = write_review_page(run, manifest)
    html = page.read_text()
    assert page.name == "review.html"
    assert html.count('type="checkbox"') == 4, "one checkbox per frame"
    assert "copy curation.json" in html
    assert "navigator.clipboard" in html and "execCommand" in html  # fallback path
    assert "preview.gif" in html and "contact-sheet.png" in html
    for fr in manifest["frames"]:
        assert fr["file"] in html

    # no rejections = no changes
    cur = run / "curation.json"
    cur.write_text(json.dumps({"keep": [0, 1, 2, 3], "reject": []}))
    res = apply_curation(run, cur)
    assert res["rejected"] == 0 or res.get("note")

    # seed a pre-curation validation.json so re-validation is observable
    from farmer.qa import validate
    validate(frames, [0.0, 0.5, 0.6, 0.7], 4, run, fps=8.0, name="probe")
    stale = json.loads((run / "validation.json").read_text())
    assert stale["frames_found"] == 4

    # reject frames 1 and 3 -> repacked run has 2 frames
    cur.write_text(json.dumps({"keep": [0, 2], "reject": [1, 3]}))
    res = apply_curation(run, cur)
    assert res["kept"] == 2 and res["rejected"] == [1, 3]
    new_man = json.loads((run / "manifest.json").read_text())
    assert len(new_man["frames"]) == 2
    for fr in new_man["frames"]:
        assert (run / fr["file"]).is_file()
    assert len(list((run / "frames").glob("*.png"))) == 2
    assert (run / "curation-applied.json").is_file()
    assert (run / "review.html").is_file(), "review page regenerated after curation"
    # validation.json must describe the curated set, not the original run
    reval = json.loads((run / "validation.json").read_text())
    assert reval["frames_found"] == 2 and reval["frames_declared"] == 2, \
        "apply-curation must re-validate the repacked frames"
    assert len(reval["per_frame"]) == 2
    assert reval["per_frame"][1]["torso_motion_px"] == 0.6, \
        "torso motion carried over for kept frames"
    assert "curated: kept 2/4" in reval.get("note", "")
    assert "revalidated_pass" in res

    # out-of-range and reject-everything are refused
    cur.write_text(json.dumps({"reject": [7]}))
    try:
        apply_curation(run, cur)
        raise AssertionError("out-of-range reject should have raised")
    except ValueError:
        pass
    cur.write_text(json.dumps({"reject": [0, 1]}))
    try:
        apply_curation(run, cur)
        raise AssertionError("rejecting every frame should have raised")
    except ValueError:
        pass

print("test_curation OK")
