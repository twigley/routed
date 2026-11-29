from pcbroute.verify import practice


def _fp(ref, value, fpid, x, y, pads, rot=0):
    ps = " ".join(f'(pad "{n}" smd rect (at {px} {py}) (size 0.5 0.5) (layers "F.Cu") (net "{net}"))'
                  for n, px, py, net in pads)
    return (f'(footprint "{fpid}" (layer "F.Cu") (at {x} {y} {rot}) (property "Reference" "{ref}") '
            f'(property "Value" "{value}") {ps})')


def test_practice_decoupling_distance_and_fab_minimums(tmp_path):
    ic = _fp("U1", "MCU", "Package_SO:SOIC-8", 10, 10,
             [("1", -2, 0, "+3V3"), ("2", -2, 1, "GND")] + [(str(k), 2, k - 5, f"S{k}") for k in range(3, 9)])
    near = _fp("C1", "100nF", "Capacitor_SMD:C_0402", 7, 10, [("1", 0, 0, "+3V3"), ("2", 0, 1, "GND")])
    far = _fp("C2", "100nF", "Capacitor_SMD:C_0402", 10, 0, [("1", 0, 0, "+3V3"), ("2", 1, 0, "GND")], rot=90)
    b = tmp_path / "b.kicad_pcb"
    b.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) {ic} {near} {far}'
                 ' (via (at 5 5) (size 0.18) (drill 0.1) (layers "F.Cu" "B.Cu") (net "GND")))')
    r = practice.check(b, "jlcpcb")
    assert [(s["rule"], s["refs"]) for s in r["should"]] == [("decoupling", ["C2.1", "U1.1"])]  # C1 is 1 mm away
    assert {m["rule"] for m in r["must"]} == {"jlcpcb via drill", "jlcpcb via pad", "jlcpcb via ring"}
    assert r["counts"]["cost"] == 1  # a 0.1 mm hole would cost extra even if it were allowed
    assert practice.check(b, "none")["must"] == []
