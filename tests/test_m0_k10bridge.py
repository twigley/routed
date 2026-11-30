"""R1 option (b): KiCad 10 -> 9 down-conversion for the engine, and splicing routed copper back."""
from pathlib import Path

from pcbroute.io import downconvert, sexpr, splice

FIX = Path(__file__).parent / "fixtures"
K9 = FIX / "ecc83/ecc83-pp.kicad_pcb"
K10 = FIX / "ecc83_k10/ecc83-pp.kicad_pcb"


def _copper(root):
    return sorted(sexpr.dumps(n) for n in root[1:] if isinstance(n, sexpr.Node) and n.head in splice.COPPER_HEADS)


def _rest(root):
    return [sexpr.dumps(n) for n in root[1:] if isinstance(n, sexpr.Node) and n.head not in splice.COPPER_HEADS]


def test_sexpr_semantic_roundtrip():
    for p in FIX.glob("*/*.kicad_pcb"):
        t = p.read_text(encoding="utf-8")
        assert sexpr.parse(sexpr.dumps(sexpr.parse(t))) == sexpr.parse(t)


def test_downconvert_matches_kicad9_save():
    """Down-converted K10 file has the same nets on the same items as KiCad 9's own save of the board."""
    k10, _ = downconvert.downconvert_tree(sexpr.parse(K10.read_text(encoding="utf-8")))
    k9 = sexpr.parse(K9.read_text(encoding="utf-8"))
    assert k10.child("version")[1] == downconvert.K9_VERSION

    def nets(root):  # map code->name, then list net names per copper item / pad / zone in file order
        table = {n[1]: n[2] for n in root.children("net")}
        out = []
        def walk(n):
            for c in n[1:]:
                if isinstance(c, sexpr.Node):
                    if c.head == "net" and n is not root:
                        out.append((n.head, table[c[1]]))
                    walk(c)
        walk(root)
        return out
    assert nets(k10) == nets(k9)
    assert {n[2] for n in k10.children("net")} <= {n[2] for n in k9.children("net")}


def test_splice_reproduces_k10_board(tmp_path):
    out = tmp_path / "spliced.kicad_pcb"
    r = splice.splice_copper(K10, K9, out)
    assert r["nets_by_name"] and r["inserted"] == r["removed"] > 0
    a, b = sexpr.parse(K10.read_text(encoding="utf-8")), sexpr.parse(out.read_text(encoding="utf-8"))
    assert _copper(a) == _copper(b) and _rest(a) == _rest(b)


def test_hatch_fill_becomes_solid_even_in_a_k9_file(tmp_path):
    from pcbroute.io.downconvert import downconvert_file
    src, dst = tmp_path / "a.kicad_pcb", tmp_path / "b.kicad_pcb"
    src.write_text('(kicad_pcb (version 20241229) (gr_rect (start 0 0) (end 1 1) (fill hatch) (layer "Cmts.User")) '
                   '(zone (net 1) (fill yes (thermal_gap 0.5))) (generated (uuid "g") (type tuning_pattern)) '
                   '(image (at 1 1) (layer "F.SilkS") (data "AAAA")))')
    r = downconvert_file(src, dst)
    assert r["converted"] and r["engine_fixes"] == 3
    t = dst.read_text()
    assert "hatch" not in t and "(fill yes)" in t and "thermal_gap" in t
    assert "tuning_pattern" not in t and "(image" not in t
