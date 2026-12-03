"""Make the Chinese web fonts: subsets of Noto Serif SC and Smiley Sans.

The brand fonts have no Chinese characters. Headings (Faberge) get Noto Serif SC Light and
italic accents (Aquawax Fx italic) get Smiley Sans, renamed "PC Accent SC" because
"Smiley" and "得意黑" are Reserved Font Names under its licence. The subsets contain only the characters
used in i18n/zh-Hans.json, so they stay small. Run it again after adding translations; the
build stops when a page uses a character the subsets do not cover.

Needs fontTools and brotli (pip install fonttools brotli) and the two OFL source fonts:
  https://github.com/google/fonts/tree/main/ofl/notoserifsc  (NotoSerifSC[wght].ttf)
  https://github.com/atelier-anchor/smiley-sans/releases      (SmileySans-Oblique.ttf)

    python3 fonts.py NotoSerifSC[wght].ttf SmileySans-Oblique.ttf
"""

import argparse
import json
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = Path(__file__).parent
OUT = HERE / "overrides" / "fonts"
CJK = range(0x2E80, 0xFFFF)  # CJK radicals, punctuation, ideographs, full-width forms


def characters():
    data = json.loads((HERE / "i18n" / "zh-Hans.json").read_text())
    text = "".join(data["text"].values()) + "，。、：；！？（）《》“”‘’…—·"
    return sorted({c for c in text if ord(c) in CJK or c in "“”‘’…—·"})


def rename(font, family):
    """Give a modified font a new name, as the OFL requires for Reserved Font Names."""
    table = font["name"]
    for record in list(table.names):
        if record.nameID in (1, 3, 4, 6, 16, 17, 18, 21, 22):
            table.removeNames(nameID=record.nameID)
    for name_id, value in {1: family, 2: "Regular", 3: family, 4: family, 6: family.replace(" ", "")}.items():
        table.setName(value, name_id, 3, 1, 0x409)
        table.setName(value, name_id, 1, 0, 0)


def make(source, target, chars, weight=None, family=None):
    font = TTFont(source)
    if weight is not None and "fvar" in font:
        font = instancer.instantiateVariableFont(font, {"wght": weight})
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.notdef_outline = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=[ord(c) for c in chars])
    subsetter.subset(font)
    if family:
        rename(font, family)
    font.flavor = "woff2"
    font.save(target)
    print(f"{target.name}: {len(chars)} characters, {target.stat().st_size // 1024} KB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("noto_serif_sc", type=Path)
    parser.add_argument("smiley_sans", type=Path)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    chars = characters()
    make(args.noto_serif_sc, OUT / "noto-serif-sc-light.woff2", chars, weight=300)
    make(args.smiley_sans, OUT / "pc-accent-sc.woff2", chars, family="PC Accent SC")
    (OUT / "characters.txt").write_text("".join(chars) + "\n")
