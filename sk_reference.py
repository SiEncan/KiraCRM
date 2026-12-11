"""Acuan SK aplikasi, terpisah dari statistik dan pemilihan periode Lampiran 8."""

from collections import defaultdict
import re
import unicodedata


def normalize_sk_text(value):
    """Samakan penulisan tanpa menghapus arti tanda batas <, <=, >, dan >=."""

    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    signs = {
        "<=": " lessequal ", "≤": " lessequal ",
        ">=": " greaterequal ", "≥": " greaterequal ",
        "<": " lessthan ", ">": " greaterthan ",
    }
    text = re.sub(r"<=|>=|≤|≥|<|>", lambda match: signs[match[0]], text)
    return "".join(re.findall(r"[^\W_]+", text))


class SKRuleBook:
    """Cari aturan dari katalog SK, bukan dari ada/tidaknya laporan suatu periode."""

    def __init__(self, catalog):
        if catalog["schema_version"] != 1:
            raise ValueError("Versi katalog acuan SK tidak didukung.")
        self.catalog = catalog
        self.rules = catalog["rules"]
        self.mapped_rules = catalog["mapped_rules"]
        self.aliases = {
            version: {normalize_sk_text(old): normalize_sk_text(new) for old, new in names.items()}
            for version, names in catalog["category_aliases"].items()
        }
        self.exact = defaultdict(list)
        self.mapped = defaultdict(list)
        self.known_categories = set()
        for rule in self.rules:
            category = normalize_sk_text(rule["category"])
            self.known_categories.add(category)
            self.exact[(rule["version"], category, normalize_sk_text(rule["description"]))].append(rule)
        for rule in self.mapped_rules:
            pair = (normalize_sk_text(rule["input_category"]), normalize_sk_text(rule["input_detail"]))
            self.known_categories.add(pair[0])
            self.mapped[pair].append(rule)

    @staticmethod
    def _base():
        return dict(
            available=False,
            version=None,
            bands=[],
            selection_reason="Acuan pembanding dipilih berdasarkan kecocokan rincian pada dua SK.",
            note=(
                "Acuan berasal dari dua SK yang digunakan dalam penelitian; bukan "
                "verifikasi pembaruan peraturan setelah 2025."
            ),
        )

    @staticmethod
    def _resolve(rows, base, version, reason, match):
        unique = {}
        for rule in rows:
            signature = (
                normalize_sk_text(rule["description"]),
                tuple((band["score"], band["lower"], band["upper"]) for band in rule["bands"]),
                rule["special"],
            )
            unique.setdefault(signature, rule)
        if not unique:
            return dict(base, version=version, reason=f"Acuan SK {version} untuk rincian ini belum tersedia di aplikasi.")
        if len(unique) != 1:
            return dict(
                base, version=version,
                reason="Acuan waktu belum dapat ditampilkan karena ditemukan beberapa aturan yang berbeda.",
            )
        rule = next(iter(unique.values()))
        if not rule["bands"] and not rule["special"]:
            return dict(base, version=version, reason="Rentang waktu untuk rincian ini belum tersedia di aplikasi.")
        filename = "99-2022" if version == "99/2022" else "175-2025"
        page = rule["page"]
        return dict(
            base, available=True, version=version, bands=rule["bands"],
            special=rule["special"], page=page, description=rule["description"],
            match=match or rule.get("match", "Sesuai isi"),
            source_url=f"/documents/sk-{filename}.pdf" + (f"#page={page}" if page else ""),
            source_note=rule["source_note"], selection_reason=reason,
        )

    def reference(self, isian, preferred_2025):
        base = self._base()
        category = normalize_sk_text(isian["kategori_laporan"])
        detail = normalize_sk_text(isian["rincian_masalah"])
        if not detail:
            return dict(base, reason="Pilih rincian masalah untuk melihat acuan waktu pada SK Sekda.")
        pair = (category, detail)

        # Seluruh aturan SK 2025 diperiksa lebih dahulu. Tanggal masuk, banyaknya
        # laporan, dan keputusan versi SK pada Lampiran 8 tidak dibaca di sini.
        current_category = self.aliases.get("175/2025", {}).get(category, category)
        exact = self.exact[("175/2025", current_category, detail)]
        if exact:
            return self._resolve(
                exact, base, "175/2025",
                "Kategori dan rincian cocok dengan aturan pada SK 175/2025.", "Tepat",
            )

        # Ketentuan umum berlaku walaupun dataset tidak memiliki laporan dari
        # masa SK 2025 untuk kategori ini.
        if detail == "lainlain" and category in self.known_categories:
            return self._resolve(
                [self.catalog["general_2025"]], base, "175/2025",
                "Rincian Lain-lain menggunakan ketentuan umum pada SK 175/2025.", "Lain-lain",
            )

        mapped = self.mapped[pair]
        if pair in preferred_2025:
            return self._resolve(
                [r for r in mapped if r["version"] == "175/2025"], base, "175/2025",
                "Acuan SK 175/2025 dipilih berdasarkan pasangan rincian yang sudah diperiksa.", None,
            )

        # Pemetaan yang belum mempunyai pasangan 2025 identik atau disetujui
        # dipertahankan. Kemiripan kata tidak digunakan untuk menebak pasangan.
        if mapped:
            candidates = [r for r in mapped if r["fallback"]]
            version = "175/2025" if any(r["version"] == "175/2025" for r in candidates) else "99/2022"
            return self._resolve(
                [r for r in candidates if r["version"] == version], base, version,
                base["selection_reason"], None,
            )

        old_category = self.aliases.get("99/2022", {}).get(category, category)
        old = self.exact[("99/2022", old_category, detail)]
        if old:
            return self._resolve(old, base, "99/2022", base["selection_reason"], "Tepat")
        return dict(base, reason="Acuan waktu untuk rincian ini belum tersedia di aplikasi.")
