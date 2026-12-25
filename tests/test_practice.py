from copperway.verify import practice


def _fp(ref, value, fpid, x, y, pads, rot=0):
    ps = " ".join(f'(pad "{n}" smd rect (at {px} {py}) (size 0.5 0.5) (layers "F.Cu") (net "{net}"))'
                  for n, px, py, net in pads)
    return (f'(footprint "{fpid}" (layer "F.Cu") (at {x} {y} {rot}) (property "Reference" "{ref}") '
            f'(property "Value" "{value}") {ps})')


def _board(tmp_path, *parts, extra=""):
    b = tmp_path / "b.kicad_pcb"
    b.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) {" ".join(parts)} {extra})')
    return b


IC = _fp("U1", "MCU", "Package_SO:SOIC-8", 10, 10,
         [("1", -2, 0, "+3V3"), ("2", -2, 1, "GND")] + [(str(k), 2, k - 5, f"S{k}") for k in range(3, 9)])
NEAR = _fp("C1", "100nF", "Capacitor_SMD:C_0402", 7, 10, [("1", 0, 0, "+3V3"), ("2", 0, 1, "GND")])
FAR = _fp("C2", "100nF", "Capacitor_SMD:C_0402", 10, 0, [("1", 0, 0, "+3V3"), ("2", 1, 0, "GND")], rot=90)
# 4-pin crystal on U1's S3 / S4 with its case pins on GND (GND caps are not its load caps)
XTAL = _fp("Y1", "8MHz", "Crystal:Crystal_SMD_3225-4Pin", 14, 8.5,
           [("1", 0, -0.5, "S3"), ("2", 0.5, 0, "GND"), ("3", 0, 0.5, "S4"), ("4", -0.5, 0, "GND")])


def test_practice_decoupling_per_ic_pin_and_fab_minimums(tmp_path):
    b = _board(tmp_path, IC, NEAR, FAR, XTAL,
               extra='(via (at 5 5) (size 0.18) (drill 0.1) (layers "F.Cu" "B.Cu") (net "GND"))')
    r = practice.check(b, "jlcpcb")
    assert r["should"] == []  # U1's supply pin has C1 1 mm away; a far extra cap (C2) is fine
    assert {m["rule"] for m in r["must"]} == {"jlcpcb via drill", "jlcpcb via pad", "jlcpcb via ring"}
    assert r["counts"]["cost"] == 1  # a 0.1 mm hole would cost extra even if it were allowed
    assert practice.check(b, "none")["must"] == []


def test_practice_flags_an_ic_pin_without_a_close_cap(tmp_path):
    r = practice.check(_board(tmp_path, IC, FAR), None)
    assert [(s["rule"], s["refs"]) for s in r["should"]] == [("decoupling", ["U1.1", "C2.1"])]  # 10 mm away


def test_corpus_frame_keeps_mechanics_and_inner_planes(tmp_path):
    from copperway.bench import corpus
    from copperway.io import sexpr
    j1 = _fp("J1", "USB_C", "Connector_USB:USB_C_Receptacle", 2, 2, [("1", 0, 0, "VBUS")])
    u1 = IC.replace('(layer "F.Cu")', '(layer "B.Cu")', 1)
    zone = lambda lay, extra="": f'(zone (net 1) (net_name "GND") (layer "{lay}") {extra} (polygon (pts (xy 0 0) (xy 9 0) (xy 9 9))))'  # noqa: E731
    b = _board(tmp_path, j1, u1, extra='(segment (start 0 0) (end 1 1) (width 0.2) (layer "F.Cu") (net 1)) '
               '(via (at 5 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1)) '
               + zone("F.Cu") + zone("In1.Cu") + zone("F.Cu", "(keepout (tracks not_allowed))"))
    info = corpus.make_frame(b, tmp_path / "frame.kicad_pcb")
    root = sexpr.parse((tmp_path / "frame.kicad_pcb").read_text())
    assert info == {"pinned": ["J1"], "both_sides": True}
    assert [corpus._ref(f) for f in root.children("footprint")] == ["J1"]
    assert not root.children("segment") and not root.children("via")
    assert len(root.children("zone")) == 2  # the inner plane and the keep-out; the outer pour was drawn around U1
    info = corpus.make_frame(b, tmp_path / "frame2.kicad_pcb", ics=True)  # a user placed the IC too
    assert info["pinned"] == ["J1", "U1"]
    assert [corpus._ref(f) for f in sexpr.parse((tmp_path / "frame2.kicad_pcb").read_text()).children("footprint")] == ["J1", "U1"]


def test_corpus_frame_pins_overhanging_parts_and_drops_their_labels(tmp_path):
    from copperway.bench import corpus
    from copperway.io import sexpr
    crt = lambda x0, y0, x1, y1: f'(fp_rect (start {x0} {y0}) (end {x1} {y1}) (layer "F.CrtYd"))'  # noqa: E731
    fader = _fp("A1", "fader", "misc:Fader", 10, 18, []).replace("(property", crt(-8, -3, 8, 3) + " (property", 1)
    u1 = IC.replace("(property", crt(-3, -5, 3, 5) + " (property", 1)
    b = _board(tmp_path, fader, u1, extra='(gr_rect (start 0 0) (end 20 20) (layer "Edge.Cuts")) '
               '(gr_text "SDA" (at 11 9) (layer "B.SilkS")) (gr_text "v1" (at 2 2) (layer "F.SilkS"))')
    info = corpus.make_frame(b, tmp_path / "frame.kicad_pcb")
    root = sexpr.parse((tmp_path / "frame.kicad_pcb").read_text())
    assert info["pinned"] == ["A1"]  # its courtyard reaches past the outline: placed for the panel
    assert [sexpr.unquote(t[1]) for t in root.children("gr_text")] == ["v1"]  # U1's label went with U1
