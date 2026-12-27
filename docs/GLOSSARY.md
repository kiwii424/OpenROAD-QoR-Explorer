# Glossary

For readers outside chip design; chip people can skip this page.

Why the metrics matter: a design that misses timing cannot run at its intended clock. The slowest signal path finishes late, so the chip must be clocked slower or reworked. Power decides heat and battery life, and the tools buy speed by spending power (bigger gates, extra buffers). Chip designers constantly trade clock speed against energy and area; the four knobs here, especially the clock constraint, are how they make that trade.

| term | meaning |
|---|---|
| RTL | the program-like source description of the chip (Verilog) |
| GDS | the final geometric layout file a factory manufactures from |
| flow | the automated pipeline from RTL to GDS: synthesis, floorplan, placement, clock-tree synthesis (CTS), routing |
| PDK | the description of a manufacturing process the tools target; ASAP7 is an academic "predictive" 7 nm PDK, open and fab-independent |
| QoR | quality of results: the vector of outcome metrics (timing, power, area, wirelength) |
| SDC | the constraints file; its main content here is the demanded clock period |
| worst slack (WNS) | timing margin of the single worst signal path, in picoseconds; negative = the chip misses the demanded clock by that much |
| TNS | the same deficit summed over all failing paths |
| hold slack | the complementary check that signals do not arrive too early |
| CORE_UTILIZATION | fraction of the core area the logic cells may occupy |
| PLACE_DENSITY | how tightly the placer packs cells inside that area |
| DRC | design rule check: geometric rules the layout must satisfy to be manufacturable |
| buffers / upsizing | cells the optimizer inserts or enlarges to gain speed, at a power and area cost |
