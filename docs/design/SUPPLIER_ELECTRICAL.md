# Supplier and critical signal checks

12 December 2026 review, updated 13 December 2026. The examples assume a KiCad board with saved zone fills. Substitute your board's net names and design targets.

## Check the selected process

```bash
copperway verify out/best/board.kicad_pcb --strict --fab jlcpcb
```

Read `practice.must` for measured violations of the selected profile. A strict run fails if this list contains an entry. The worst pair of features, measured gap and applicable limit are grouped by rule, source and limit. Feature coordinates use mm.

The [JLCPCB capabilities table](https://jlcpcb.com/capabilities/pcb-capabilities/) distinguishes track spacing, pad spacing and component hole rings. The checker applies these feature limits.

| Feature | Limit applied | Scope |
|---|---|---|
| Different-net SMD pads | 0.15 mm or the larger general clearance | Pads on a common copper layer |
| Plated component hole ring, 1 oz | 0.18 mm for two layers, 0.15 mm for multilayer | Ordinary drilled pads |
| Plated component hole ring, 2 oz | 0.254 mm | Two layers and multilayer. Via rings have their own limits. |

Read `practice.fab_coverage` for the source, review date, nominal outer copper thickness and assumptions. The GPU routing report uses `fab.coverage`. The supplier recommends larger 1 oz rings than its absolute minima. The report lists this recommendation separately when the nominal 1 oz thickness is present.

The checker uses the first outer copper thickness from the KiCad stack-up. It assumes 1 oz when the thickness is missing and switches to the heavier profile at 0.060 mm. Check the selected process before ordering. This approximation does not cover asymmetric stack-ups or qualify unusual copper weights. PCBWay heavy-copper limits require confirmation. Profiles use a 0.001 mm measurement tolerance for pad gaps and ring widths. KiCad DRC handles touching or overlapping copper. Check custom pads separately.

### Review the supplier advice

`practice.supplier_review` contains advisory findings. They do not change the exit code. The board file cannot establish the ordered mask colour or supplier process. Each conditional finding names the colour or package combination to review.

- **JLCPCB solder mask.** The checker compares copper spacing between SMD pads with openings on the same side against the published spacing for a mask bridge. A copper gap alone cannot prove a mask bridge survives the final artwork.
- **PCBWay solder mask.** The checker estimates the opening gap by subtracting both mask margins from the copper gap. It uses pad, footprint and board margins in that order. Limits come from the normal process column of [PCBWay's capabilities table](https://www.pcbway.com/capabilities.html). Other process tiers can differ.
- **JLCPCB assembly.** The checker identifies common chip, QFN, QFP, SOIC, SOP, SOT and BGA footprint names. It compares nearest pad edges on separate components with the [recommended SMD component spacing](https://jlcpcb.com/help/article/minimum-spacing-for-smd-components). This is a screening estimate. Check the actual body dimensions, placement tolerance, stencil and inspection access. Unrecognised names do not receive a package spacing check.

Check `recognised_packages`, `smd_footprints` and `unsupported_shape_pads` before relying on an empty list. The mask screen excludes coincident copper, vias, custom pad shapes, chamfers and drawn mask graphics. Confirm merged apertures, mask webs and drill or etch variation from the final Gerbers and the manufacturer's review.

## Review a critical signal

Save a file such as `nets.json`. Use the exact KiCad net names. The numbers below illustrate the file format. Use your own schematic, interface specification and stack-up to choose limits.

```json
{
  "DATA_P": {
    "reference": "GND",
    "layers": ["F.Cu"],
    "reference_layers": ["In1.Cu"],
    "pair": "DATA_N",
    "max_skew_mm": 0.25,
    "impedance_ohm": 90,
    "impedance_tolerance_pct": 10
  }
}
```

```bash
copperway verify out/best/board.kicad_pcb --strict --critical-nets nets.json
```

Only `reference` is required for each signal. Omit `layers` to allow all signal layers. Omit `reference_layers` to consider all adjacent copper layers. Specify the mate separately as a top-level key to inspect its own gaps, transitions and allowed layers. On a two-layer board use `B.Cu` as the reference layer for front traces.

Read `critical_nets.nets` after verification. Findings are advisory.

| Field | Interpretation |
|---|---|
| `gaps` | First uncovered sample on a segment or no permitted adjacent reference layer |
| `boundaries` | A crossing or a change in same-net fill polygons that warrants inspection. A polygon boundary alone cannot prove an isolated island. |
| `transitions` | Signal layer changes at shared track ends, candidate reference layers and distance to the nearest reference via. No universal distance limit is assumed. |
| `pair` | Length difference in mm, compared with `max_skew_mm` if present. The calculation uses the shared footprint span where available and falls back to total track lengths. |
| `impedance` | Estimated front-layer microstrip impedance range and maximum percentage deviation. A supplied tolerance enables a comparison. |
| `unknown` | Missing data or unsupported conditions. Read this even if another finding sets the status to `review`. |

For an incomplete board the checker withholds skew and impedance comparisons. For impedance it also requires usable stack-up data and reference coverage. The estimates use our numerical field solution. See the [impedance design note](IMPEDANCE_SOURCES.md) for its accuracy and limits. A supplied pair selects the differential solution for matched parallel segments of equal width over a shared fill. Variable or ambiguous spacing, unsupported layers and missing material data leave the estimate unknown.

Track centreline sampling uses a maximum step of 0.1 mm. Polygon intersection checks can flag narrow slits between samples. Arcs use two chords. These checks do not verify the electrical return loop, via connectivity, propagation delay, impedance through bends or actual manufactured geometry. See [TI's high-speed layout guide, sections 3.4 and 3.5](https://www.ti.com/lit/an/slla414a/slla414a.pdf) for return-path considerations. Confirm electrical performance with the appropriate simulation or measurement.
