"""Turn the club's local rules PDF into JSON for the website.

Usage: python rules_to_json.py latest_rules.pdf latest_rules.json

The club keeps editing the PDF in Word as before. This reads its text and
keeps the wording exactly; it only works out the structure:
  "1. OUT OF BOUNDS"           a numbered permanent rule
  "a) ..."                     a lettered point inside a rule
  "Temporary Local Rules"      start of the temporary (seasonal) rules
  "MLR E-12 - ..." / "Model Local Rule E-2"   a temporary rule heading
If the PDF no longer looks like that, it stops with an error and the
existing JSON is left alone, so the website keeps showing the last good copy.
"""
import hashlib, json, re, sys
from datetime import datetime, timezone
from pypdf import PdfReader

RULE = re.compile(r"^(\d{1,2})\.\s+(.+)$")
ITEM = re.compile(r"^([a-z])\)\s+(.+)$")
TEMP = re.compile(r"^temporary local rules?$", re.I)
TEMP_RULE = re.compile(r"^(MLR\s|Model Local Rule\s)", re.I)


def clean(s):
    return re.sub(r"\s+", " ", s).strip()


def pdf_date(meta):
    raw = (meta or {}).get("/ModDate") or (meta or {}).get("/CreationDate")
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})", raw or "")
    return f"{m[1]}-{m[2]}-{m[3]}" if m else None


def parse(lines):
    title, rules, temp, cur, mode = None, [], [], None, "head"

    def add_text(text, new_para):
        blocks = cur["body"]
        if blocks and not new_para:
            blocks[-1]["text"] = clean(blocks[-1]["text"] + " " + text)
        else:
            blocks.append({"type": "p", "text": clean(text)})

    prev = ""
    for raw in lines:
        line = clean(raw)
        if not line:
            prev = ""
            continue
        if mode == "head":
            if re.search(r"local rules", line, re.I):
                title, mode = line, "perm"
            continue
        if TEMP.match(line):
            mode, cur, prev = "temp", None, ""
            continue
        if mode == "perm" and (m := RULE.match(line)):
            cur = {"n": int(m[1]), "heading": m[2].strip() if m[2].strip().endswith("etc.") else m[2].strip().rstrip(" ."), "body": []}
            rules.append(cur); prev = ""
            continue
        if mode == "temp" and TEMP_RULE.match(line) and len(line) < 90 and not line.endswith("."):
            cur = {"heading": line, "body": []}
            temp.append(cur); prev = ""
            continue
        if cur is None:
            raise SystemExit(f"Text found outside any rule: {line!r}")
        if m := ITEM.match(line):
            cur["body"].append({"type": "li", "label": m[1], "text": clean(m[2])})
        else:
            new_para = (not prev) or prev.endswith((".", ":")) or line.startswith(('"', "“"))
            if cur["body"] and cur["body"][-1]["type"] == "li" and prev and not new_para:
                cur["body"][-1]["text"] = clean(cur["body"][-1]["text"] + " " + line)
            else:
                add_text(line, new_para)
        prev = line
    return title, rules, temp


def check(title, rules, temp):
    if not title:
        raise SystemExit("No 'Local Rules' title found in the PDF")
    if len(rules) < 3:
        raise SystemExit(f"Only {len(rules)} numbered rules found")
    nums = [r["n"] for r in rules]
    if nums != list(range(1, len(rules) + 1)):
        raise SystemExit(f"Rule numbers are not 1, 2, 3...: {nums}")
    for r in rules + temp:
        if not r["body"]:
            raise SystemExit(f"Rule has no text: {r['heading']!r}")


def main(src, out):
    data = open(src, "rb").read()
    reader = PdfReader(src)
    lines = "\n".join(p.extract_text() or "" for p in reader.pages).splitlines()
    title, rules, temp = parse(lines)
    check(title, rules, temp)
    doc = {
        "title": title,
        "source": src.split("/")[-1],
        "pdf_date": pdf_date(reader.metadata),
        "pdf_sha256": hashlib.sha256(data).hexdigest(),
        "converted": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rules": rules,
        "temporary": temp,
    }
    try:
        old = json.load(open(out))
        if old.get("pdf_sha256") == doc["pdf_sha256"]:
            print("PDF unchanged, nothing to do"); return
    except (FileNotFoundError, ValueError):
        pass
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"Wrote {out}: {len(rules)} rules, {len(temp)} temporary rules")


if __name__ == "__main__":
    main(*sys.argv[1:3])
