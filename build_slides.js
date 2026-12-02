const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require("/root/.claude/skills/synced/dc1f5900-e827-43b8-adbc-72d22b01175d_1af574ff-d217-4e0e-b236-3f97eafafadf/pptx/scripts/apply_theme.js");

const FIG = path.join(__dirname, "..", "figures");
const S = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "results", "stats.json")));
const f0 = (x) => Math.round(Number(x)).toLocaleString("en-US");
const f1 = (x) => Number(x).toFixed(1), f2 = (x) => Number(x).toFixed(2);

const THEME = {
  name: "Pharmacy Access",
  headFontFace: "Cambria", bodyFontFace: "Calibri",
  colors: {
    dk1: "1B1F24", lt1: "FFFFFF", dk2: "16324F", lt2: "EEF3F8",
    accent1: "16324F", accent2: "F47230", accent3: "00B894", accent4: "257DE0",
    accent5: "F2A600", accent6: "6B7785", hlink: "257DE0", folHlink: "6A4CE2",
  },
};
const NAVY = "16324F", ORANGE = "F47230", AQUA = "00B894", BLUE = "257DE0", MUTED = "6B7785", TINT = "EEF3F8";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Pharmacy Access by Transit in Atlanta";
pres.author = "Amleset Abrhale, Jonathan Musselwhite, Olawumi O. Oladapo";
const C = pres.SchemeColor;

// ---------- layouts ----------
pres.defineSlideMaster({
  title: "DARK_TITLE",
  background: { color: NAVY },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.0, w: 11.7, h: 1.6, fontFace: "Cambria", fontSize: 42, bold: true, color: "FFFFFF", valign: "bottom", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 3.8, w: 11.7, h: 1.2, fontSize: 20, color: "CADCFC", valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: "FFFFFF" },
  margin: [0.5, 0.6, 0.6, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.9, fontFace: "Cambria", fontSize: 30, bold: true, color: NAVY, valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "DATA 404 · Pharmacy transit access in Atlanta", options: { x: 0.6, y: 7.05, w: 6, h: 0.3, fontSize: 10, color: MUTED, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.05, w: 0.5, h: 0.3, fontSize: 10, color: MUTED, align: "right" },
});

function pngSize(file) { const b = fs.readFileSync(file); return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) }; }
function fig(slide, name, x, y, maxW, maxH, alt) {
  const f = path.join(FIG, name); const { w, h } = pngSize(f);
  let W = maxW, H = maxW * h / w;
  if (H > maxH) { H = maxH; W = maxH * w / h; }
  slide.addImage({ path: f, x: x + (maxW - W) / 2, y, w: W, h: H, altText: alt || name, objectName: name });
}
function text(slide, t, o) { slide.addText(t, { isTextBox: true, fontSize: 16, color: "1B1F24", valign: "top", margin: 0.05, ...o }); }
function bullets(slide, items, o) {
  slide.addText(items.map((t, i) => ({ text: t, options: { bullet: { indent: 18 }, breakLine: i < items.length - 1, paraSpaceAfter: 8 } })),
    { isTextBox: true, fontSize: 16, color: "1B1F24", valign: "top", margin: 0.05, ...o });
}
function card(slide, x, y, w, h, name) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, fill: { color: TINT }, line: { color: TINT }, rectRadius: 0.12, objectName: name });
}
function stat(slide, x, y, w, big, label, color) {
  text(slide, big, { x, y, w, h: 1.0, fontSize: 54, bold: true, color, fontFace: "Cambria", margin: 0 });
  text(slide, label, { x, y: y + 1.05, w, h: 0.9, fontSize: 15, color: "1B1F24", margin: 0 });
}
const sec = (t) => pres.addSection({ title: t });
const content = (sectionTitle, title) => { const s = pres.addSlide({ masterName: "CONTENT", sectionTitle }); s.addText(title, { placeholder: "title" }); return s; };

// ---------- 1. title ----------
sec("Introduction");
let s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Introduction" });
s.addText("Pharmacy Access by Transit in Atlanta", { placeholder: "title" });
s.addText("A neighborhood-level accessibility index and its relationship to income and race\nAmleset Abrhale · Jonathan Musselwhite · Olawumi O. Oladapo  |  DATA 404 · Project 3", { placeholder: "body" });
s.addNotes("Introduce the team and the project. Project 3: urban mobility and equity. Our question: where can Atlanta residents not easily reach a pharmacy on foot or by MARTA, and who lives there?");

// ---------- 2. problem ----------
s = content("Introduction", "Pharmacies are everyday health care, but not every neighborhood can reach one");
text(s, "Without a car, a pharmacy trip means walking or riding MARTA. National research finds pharmacy deserts concentrated in Black and Hispanic neighborhoods, and chain closures (including Rite Aid's exit in 2025) are making it worse.", { x: 0.6, y: 1.45, w: 12.1, h: 1.0, fontSize: 17 });
[[`${f0(S.pct_stops_within_half_mile)}%`, `of Atlanta's ${f0(S.n_stops_in_city)} bus stops are within a 10-minute walk of a pharmacy`, ORANGE],
 [`${S.walk_avg_over_1mi_nsa} of 103`, `neighborhoods (NSAs) where the average street corner is over a mile's walk from a pharmacy`, NAVY],
 [`${f0(S.share_in_lowest_quintile.black)}%`, `of Black residents live in the lowest-access fifth of neighborhoods (vs ${f0(S.share_in_lowest_quintile.white)}% of White residents)`, AQUA]]
  .forEach(([b, l, c], i) => { card(s, 0.6 + i * 4.1, 2.9, 3.8, 3.4, `stat${i}`); stat(s, 0.85 + i * 4.1, 3.2, 3.3, b, l, c); });
s.addNotes("Three numbers we will unpack. Emphasize that these are modeled access measures from public data, not surveys of actual trips.");

// ---------- 3. RQs ----------
s = content("Introduction", "Research questions and a precise definition of access");
card(s, 0.6, 1.45, 12.1, 1.35, "defcard");
text(s, [{ text: "Pharmacy transit accessibility: ", options: { bold: true, color: NAVY } },
  { text: "street-network walking distance and modeled bus/rail trip distance to the nearest pharmacy, averaged over every intersection in a neighborhood, plus the share of its bus stops within a 10-minute walk (0.5 mi) of a pharmacy." }],
  { x: 0.85, y: 1.6, w: 11.6, h: 1.1, fontSize: 16 });
[["RQ1", "Where is walking and MARTA access to pharmacies most limited, compared with the citywide average?"],
 ["RQ2", "Are lower-income communities and communities of color associated with lower access?"],
 ["RQ3", "How much would doubling bus frequency in the lowest-access neighborhoods help?"]]
  .forEach(([k, q], i) => {
    const x = 0.6 + i * 4.1;
    s.addShape(pres.shapes.OVAL, { x, y: 3.25, w: 0.85, h: 0.85, fill: { color: [ORANGE, NAVY, AQUA][i] }, line: { color: "FFFFFF" }, objectName: `rq${i}` });
    text(s, k, { x, y: 3.25, w: 0.85, h: 0.85, fontSize: 16, bold: true, color: "FFFFFF", align: "center", valign: "middle", margin: 0 });
    text(s, q, { x, y: 4.3, w: 3.8, h: 1.8, fontSize: 17 });
  });
text(s, "Users: City Council, City Planning, MARTA service planners, public-health departments, community advocates", { x: 0.6, y: 6.35, w: 12.1, h: 0.45, fontSize: 14, color: MUTED, italic: true });
s.addNotes("Feedback item 3 asked for one primary definition of access. This is it. We measure distance because it is what our network model computes; time appears only in the scenario.");

// ---------- 4. changes ----------
s = content("Introduction", "What changed after proposal feedback");
const rows = [
  ["Proposal", "Final", "Why"],
  ["All healthcare facilities", "Pharmacies only", "Facility types are not equivalent (#5)"],
  ["Vulnerability inside the index", "Access index and vulnerability profile kept separate", "Avoids building the result into the outcome (#1)"],
  ["One centroid per NPU", "Every intersection in 103 NSAs, rolled up to 25 NPUs", "Preferred approach (#4); n = 102, not 25"],
  ["\"Validated\" index", "Robustness and face-validity assessment", "More precise wording (#2)"],
  ["New routes", "Doubled frequency on existing routes", "Narrower, feasible scenario (#9)"],
];
s.addTable(rows.map((r, i) => r.map((c) => ({ text: c, options: { bold: i === 0, color: i === 0 ? "FFFFFF" : "1B1F24", fill: { color: i === 0 ? NAVY : (i % 2 ? "FFFFFF" : TINT) }, fontSize: 15, valign: "middle" } }))),
  { x: 0.6, y: 1.5, w: 12.1, colW: [3.2, 4.6, 4.3], rowH: 0.62, border: { type: "solid", pt: 0.5, color: "D5DCE4" }, margin: 0.08 });
text(s, "Vulnerability is measured with income and race only (team decision). Vehicle access, age and disability are future work.", { x: 0.6, y: 5.6, w: 12.1, h: 0.6, fontSize: 14, color: MUTED });
s.addNotes("Walk through the instructor's feedback and how each point was addressed. The biggest change is separating access from vulnerability.");

// ---------- 5. data ----------
sec("Data and methods");
s = content("Data and methods", "Four public data sources, integrated at the neighborhood (NSA) level");
[["MARTA GTFS", `${f0(S.n_stops_in_city)} city bus stops; all bus and rail trips and route shapes`, "Schedule in effect Aug 2026"],
 ["OpenStreetMap pharmacies", `${S.n_pharmacy_features_raw} features → ${S.n_pharmacies_clean} after cleaning`, "Overpass API, metro area"],
 ["OpenStreetMap walk network", "Every walkable street; intersections used as trip origins", "osmnx, cached"],
 ["ACS 2024 (ARC ArcGIS)", "103 NSAs: population, race shares, income", "2020–2024 five-year estimates"]]
  .forEach(([h, b, t], i) => {
    const x = 0.6 + (i % 2) * 6.15, y = 1.5 + Math.floor(i / 2) * 1.75;
    card(s, x, y, 5.95, 1.55, `src${i}`);
    text(s, h, { x: x + 0.25, y: y + 0.15, w: 5.5, h: 0.45, fontSize: 18, bold: true, color: NAVY });
    text(s, b, { x: x + 0.25, y: y + 0.6, w: 5.5, h: 0.45, fontSize: 15 });
    text(s, t, { x: x + 0.25, y: y + 1.02, w: 5.5, h: 0.4, fontSize: 13, color: MUTED });
  });
text(s, "Data-quality fixes", { x: 0.6, y: 5.1, w: 12.1, h: 0.4, fontSize: 17, bold: true, color: ORANGE });
bullets(s, [`Merged ${S.n_duplicates_removed} duplicate OSM pharmacies; removed 1 mis-tagged emissions-check business; flagged ${S.n_rite_aid_listed} closed Rite Aids`,
  "ArcGIS stop endpoint caps at 2,000 records, so GTFS was used for analysis · suppressed incomes left unimputed"], { x: 0.6, y: 5.5, w: 12.1, h: 1.3, fontSize: 15 });
s.addNotes("Why NSAs: they nest exactly inside NPUs, ACS publishes them directly, and 103 units give enough power for statistics. Mention the data-quality findings as evidence of careful cleaning.");

// ---------- 6. architecture ----------
s = content("Data and methods", "End-to-end system architecture");
fig(s, "fig01_architecture.png", 0.6, 1.4, 12.1, 5.4, "Workflow diagram");
s.addNotes("Stage 1 does the heavy network work and caches results. Stages 2–4 run offline, which is our backup plan for the demo. The orange box is the data-quality layer added after feedback.");

// ---------- 7. method ----------
s = content("Data and methods", "From street network to an accessibility index");
text(s, "Network modeling", { x: 0.6, y: 1.45, w: 5.9, h: 0.45, fontSize: 19, bold: true, color: NAVY });
bullets(s, ["Walk: multi-source Dijkstra labels every intersection with its nearest pharmacy",
  "Bus and rail: GTFS ride edges weighted by along-route distance; ≤ 0.25-mi walking transfers; at most 2 transfers",
  "Origins: every intersection in each NSA, not one centroid"], { x: 0.6, y: 1.95, w: 5.9, h: 3.0, fontSize: 16 });
card(s, 6.9, 1.45, 5.8, 4.9, "indexcard");
text(s, "Access index (access variables only)", { x: 7.15, y: 1.6, w: 5.4, h: 0.45, fontSize: 19, bold: true, color: NAVY });
bullets(s, ["Avg. walking distance", "Avg. bus-trip distance", "Avg. rail-trip distance", "% of bus stops ≤ 10-min walk"], { x: 7.15, y: 2.15, w: 5.4, h: 1.9, fontSize: 16 });
text(s, `z-score → orient so higher = better → equal-weight mean → rescale 0–100.\nCronbach's α = ${f2(S.cronbach_alpha)}; PCA weights ≈ equal (${Object.values(S.pca_weights).map(f2).join(", ")}).`, { x: 7.15, y: 4.2, w: 5.4, h: 1.2, fontSize: 15 });
text(s, "Vulnerability profile (separate): income + race", { x: 7.15, y: 5.5, w: 5.4, h: 0.6, fontSize: 15, bold: true, color: ORANGE });
text(s, "Statistics: Spearman (Holm-corrected) · OLS with HC3 standard errors · Mann–Whitney · sensitivity checks · k-means", { x: 0.6, y: 5.3, w: 5.9, h: 1.0, fontSize: 14, color: MUTED });
s.addNotes("0 means the lowest-access NSA in the city and 100 the highest. The scale is relative. Equal weights were chosen because they are easy to explain, and the PCA weights turn out nearly equal anyway.");

// ---------- 8. EDA stops ----------
sec("Results");
s = content("Results", "Most bus stops are far from a pharmacy");
fig(s, "fig03_stop_walk_hist.png", 0.6, 1.45, 7.6, 5.3, "Histogram of stop walking distances");
card(s, 8.6, 1.6, 4.1, 4.8, "edacard");
stat(s, 8.85, 1.85, 3.6, `${f2(S.stop_walk_median_mi)} mi`, "median walk from a bus stop to the nearest pharmacy", ORANGE);
stat(s, 8.85, 4.0, 3.6, `${f0(S.pct_stops_beyond_2_mile)}%`, "of stops are more than 2 miles away", NAVY);
s.addNotes("Exploratory analysis at the stop level. 0.5 mile is the standard 10-minute walk, and also the pharmacy-desert threshold for low-income areas with few cars.");

// ---------- 9. where ----------
s = content("Results", "RQ1: Access is lowest on the Southside and Westside");
fig(s, "fig05_npu_index.png", 0.6, 1.4, 6.4, 5.5, "Index by NPU");
const PW = S.pop_weighted;
s.addChart(pres.charts.BAR, [{ name: "Avg. walk (mi)", labels: ["North/East/Central", "Westside", "Southside"], values: [PW["North/East/Central"].walk_avg_mi, PW.Westside.walk_avg_mi, PW.Southside.walk_avg_mi].map((v) => +v.toFixed(2)) }],
  { x: 7.3, y: 1.45, w: 5.4, h: 3.3, barDir: "col", chartColors: [BLUE, ORANGE, AQUA], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.00", dataLabelFontSize: 12, dataLabelFontFace: "+mn-lt",
    showTitle: true, title: "Avg. walk to nearest pharmacy (mi), pop.-weighted", titleFontSize: 13, titleColor: "1B1F24", titleFontFace: "+mn-lt", showLegend: false,
    catAxisLabelColor: MUTED, valAxisLabelColor: MUTED, catAxisLabelFontSize: 12, valAxisLabelFontSize: 11, catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", valGridLine: { color: "E6E6E6", size: 0.5 }, catGridLine: { style: "none" }, valAxisMinVal: 0, varyColors: true, objectName: "walk_by_region" });
bullets(s, [`Lowest NPUs: ${S.npu_bottom5.map((d) => d.npu_label.replace("NPU ", "")).join(", ")} (index 18–23; citywide ${f0(PW.citywide.access_index)})`,
  `West/South median NSA ${f1(S.mw_west_south_vs_rest.median_a)} vs ${f1(S.mw_west_south_vs_rest.median_b)} elsewhere (p < 0.001)`,
  "Not uniform: NPU T (Westside) ranks 3rd"], { x: 7.3, y: 4.95, w: 5.4, h: 1.9, fontSize: 15 });
s.addNotes("This answers the proposal's success criterion: yes, the Westside and Southside score measurably lower than the citywide average. But point out NPU T as the exception, served by West End pharmacies and a Walmart.");

// ---------- 10. distances by mode ----------
s = content("Results", "The gap appears for walking, bus and rail alike");
fig(s, "fig02_distance_by_region.png", 0.6, 1.4, 12.1, 4.6, "Distance by region and mode");
text(s, "Rail adds little for most neighborhoods: stations are sparse relative to pharmacies (median rail trip 2.4 mi vs 1.3 mi walking).", { x: 0.6, y: 6.2, w: 12.1, h: 0.6, fontSize: 15, color: MUTED });
s.addNotes("Each dot is an NSA, and each distance is averaged across all of its intersections.");

// ---------- 11. relationship ----------
const Cc = S.correlations, M2 = S.ols_m2, M3 = S.ols_m3;
s = content("Results", "RQ2: Lower access goes with lower income, and more strongly with race");
fig(s, "fig08_correlation_heatmap.png", 0.6, 1.4, 7.4, 4.2, "Correlation heatmap");
card(s, 8.3, 1.45, 4.4, 5.3, "olscard");
text(s, "OLS, n = 102 (HC3 errors)", { x: 8.55, y: 1.6, w: 4.0, h: 0.45, fontSize: 18, bold: true, color: NAVY });
bullets(s, [`+1 SD economic vulnerability → index ${f1(M2.coef.z_vuln)} points (95% CI ${f1(M2.ci95.z_vuln[0])} to ${f1(M2.ci95.z_vuln[1])}), controlling for distance to downtown`,
  `R² = ${f2(M2.r2)}; VIF ≈ 1; no heteroskedasticity detected`,
  `Adding % Black: β = ${f1(M3.coef.z_black)}, R² = ${f2(M3.r2)}; the income effect reverses (collinear)`], { x: 8.55, y: 2.1, w: 4.0, h: 4.5, fontSize: 15 });
text(s, `Spearman ρ: median income ${f2(Cc.med_hh_income_2024.spearman)} · % HH < $35k ${f2(Cc.pct_hh_income_under_35k_2024.spearman)} · % Black ${f2(Cc.pct_nh_black_2024.spearman)} (all Holm p < 0.001)`, { x: 0.6, y: 5.8, w: 7.4, h: 0.9, fontSize: 14, color: MUTED });
s.addNotes("The regression is deliberately small, as the instructor advised. The takeaway: the gap follows Atlanta's racial geography more closely than income alone. Race and geography overlap almost entirely (98 of 102 NSAs), so we cannot separate them, and none of this is causal.");

// ---------- 12. equity in people ----------
s = content("Results", "Who lives in the lowest-access neighborhoods");
fig(s, "fig07_quintile_composition.png", 0.6, 1.45, 8.0, 4.6, "Composition by quintile");
card(s, 9.0, 1.6, 3.7, 4.6, "eqcard");
stat(s, 9.25, 1.85, 3.3, `${f0(S.share_in_lowest_quintile.black)}%`, "of Black residents live in the lowest-access fifth of NSAs", ORANGE);
stat(s, 9.25, 4.0, 3.3, `${f0(S.share_in_lowest_quintile.white)}%`, "of White residents do", NAVY);
text(s, `That fifth holds ${f0(S.share_in_lowest_quintile.all)}% of all residents and is 88% Black. Median household income $${f0(S.tier_table[0].med_income)} vs $${f0(S.tier_table[4].med_income)} in the top fifth.`, { x: 0.6, y: 6.2, w: 8.0, h: 0.7, fontSize: 14, color: MUTED });
s.addNotes("This translates the correlation into people. It is the clearest single equity finding.");

// ---------- 13. robustness ----------
const SE = S.sensitivity;
s = content("Results", "The ranking holds up under different weightings");
fig(s, "fig09_sensitivity.png", 0.6, 1.45, 12.1, 4.0, "Sensitivity results");
bullets(s, [`1,000 random weight sets: median rank correlation ${f2(SE.random_weights.spearman_median)}; ${f0(SE.random_weights.bottom_quintile_retained_median * 100)}% of the lowest quintile retained`,
  `Single-centroid version shares only ${SE.centroid_model.bottom10_overlap}/10 of the lowest NSAs: within-NSA walks span a median ${f2(SE.centroid_model.median_walk_spread_mi)} mi (feedback #4 confirmed)`,
  "Face validity: low scores match areas that local reporting and national research describe as pharmacy-poor"], { x: 0.6, y: 5.55, w: 12.1, h: 1.4, fontSize: 15 });
s.addNotes("We call this robustness and face-validity assessment, not validation, following feedback #2.");

// ---------- 14. clusters ----------
s = content("Results", `Three stable accessibility profiles (k-means, k = ${S.cluster_best_k})`);
const cp = ["High access", "Moderate access", "Pharmacy-access gap"].map((n) => S.cluster_profiles.find((d) => d.access_cluster === n));
const crow = [["Profile", "NSAs", "Residents", "Avg. walk", "Stops ≤10 min", "% Black", "Median income"],
  ...cp.map((c) => [c.access_cluster, String(c.n), f0(c.pop), `${f2(c.walk)} mi`, `${f0(c.stops10)}%`, `${f0(c.black)}%`, `$${f0(c.income)}`])];
s.addTable(crow.map((r, i) => r.map((c, j) => ({ text: c, options: { bold: i === 0 || j === 0, color: i === 0 ? "FFFFFF" : (i === 3 && j === 0 ? ORANGE : "1B1F24"), fill: { color: i === 0 ? NAVY : (i % 2 ? "FFFFFF" : TINT) }, fontSize: 15, align: j === 0 ? "left" : "center", valign: "middle" } }))),
  { x: 0.6, y: 1.5, w: 7.9, colW: [2.05, 0.7, 1.1, 1.05, 1.0, 0.8, 1.2], rowH: 0.6, border: { type: "solid", pt: 0.5, color: "D5DCE4" }, margin: 0.06 });
fig(s, "fig11_cluster_selection.png", 8.75, 1.45, 3.95, 3.2, "Cluster selection");
text(s, `k chosen as the most bootstrap-stable among near-best silhouettes (ARI ${f2(S.cluster_bootstrap_ari["3"])}). Silhouette ≈ 0.41 means moderately distinct groups, used only to describe profiles.`, { x: 0.6, y: 4.3, w: 7.9, h: 1.2, fontSize: 15 });
s.addNotes("Feedback #8: we justify k with both silhouette and bootstrap stability, and interpret the groups substantively. The pharmacy-access gap profile is 27 NSAs with about 105,000 residents.");

// ---------- 15. scenario ----------
const SC = S.scenario.headway_30;
s = content("Results", "RQ3: More frequent buses help, but distance is the binding constraint");
fig(s, "fig12_scenario.png", 0.6, 1.4, 6.6, 5.5, "Scenario dumbbell");
card(s, 7.6, 1.45, 5.1, 5.3, "sccard");
text(s, `Lowest-access quartile: ${S.scenario_n_target} NSAs, ${f0(S.scenario_target_pop)} residents`, { x: 7.85, y: 1.6, w: 4.7, h: 0.5, fontSize: 16, bold: true, color: NAVY });
bullets(s, [`Median trip ${f0(SC.median_min_target_base)} → ${f0(SC.median_min_target_scen)} min with a 30 → 15-min headway`,
  `Within 60 min: ${f0(SC.target_pop_within_60_base_pct)}% → ${f0(SC.target_pop_within_60_scen_pct)}% of residents`,
  "Within 30 min: 0% → 0%",
  "Pair service changes with pharmacy siting, delivery or mobile pharmacy days"], { x: 7.85, y: 2.2, w: 4.7, h: 3.4, fontSize: 16 });
text(s, "Assumptions: walk 3 mph, bus 12 mph, half-headway wait per boarding (not GTFS frequencies).", { x: 7.85, y: 5.75, w: 4.7, h: 0.8, fontSize: 13, color: MUTED });
s.addNotes("This is the narrow scenario the instructor suggested. Doubling frequency cuts about 22 minutes but no target NSA gets under 30, because they average 2.5+ miles from any pharmacy.");

// ---------- 16. dashboard ----------
sec("Demo and wrap-up");
s = content("Demo and wrap-up", "Live demo: the Streamlit dashboard");
card(s, 0.6, 1.45, 6.6, 5.3, "shotcard");
text(s, "[Insert dashboard screenshot]", { x: 0.6, y: 3.8, w: 6.6, h: 0.6, fontSize: 16, color: MUTED, italic: true, align: "center" });
[["1", "NPU overview", "index by NPU, filter by region"], ["2", "Neighborhood explorer", "best / average / worst walk for any NSA"],
 ["3", "Equity", "income vs. access, live correlations"], ["4", "Scenario", "headway, speed, target and threshold sliders"],
 ["5", "Weights", "re-weight the index and watch rankings move"]]
  .forEach(([n, h, d], i) => {
    const y = 1.5 + i * 1.03;
    s.addShape(pres.shapes.OVAL, { x: 7.6, y, w: 0.6, h: 0.6, fill: { color: i === 3 ? ORANGE : NAVY }, line: { color: "FFFFFF" }, objectName: `demo${i}` });
    text(s, n, { x: 7.6, y, w: 0.6, h: 0.6, fontSize: 15, bold: true, color: "FFFFFF", align: "center", valign: "middle", margin: 0 });
    text(s, [{ text: h, options: { bold: true, color: NAVY, breakLine: true } }, { text: d, options: { color: "1B1F24" } }], { x: 8.4, y: y - 0.05, w: 4.3, h: 0.9, fontSize: 15 });
  });
s.addNotes("Demo script (5–7 min): 1) run build_index.py to show the pipeline; 2) streamlit run dashboard/app.py; 3) NPU tab; 4) pick NSA P01 in the explorer; 5) Scenario tab: change the headway to 20 and the multiplier to 3; 6) move the weight sliders to show the rankings are stable. Backup: figures folder and saved CSVs if the Wi-Fi fails.");

// ---------- 17. ethics ----------
s = content("Demo and wrap-up", "Responsible use: what the analysis can and cannot say");
card(s, 0.6, 1.45, 5.95, 3.3, "cancard"); card(s, 6.75, 1.45, 5.95, 3.3, "cannotcard");
text(s, "Supported by the data", { x: 0.85, y: 1.6, w: 5.5, h: 0.45, fontSize: 19, bold: true, color: AQUA });
bullets(s, ["Where modeled distances to listed pharmacies are long", "Significant association with lower income and higher % Black", "Rankings stable under alternative weightings"], { x: 0.85, y: 2.15, w: 5.5, h: 2.4, fontSize: 16 });
text(s, "Not supported", { x: 7.0, y: 1.6, w: 5.5, h: 0.45, fontSize: 19, bold: true, color: ORANGE });
bullets(s, ["That residents actually use the nearest pharmacy or MARTA", "Missed prescriptions or worse health outcomes", "That income or race causes low access"], { x: 7.0, y: 2.15, w: 5.5, h: 2.4, fontSize: 16 });
text(s, "Low scores mean unmet need that calls for investment, never a case for service cuts. Limitations: stale OSM listings, distance rather than time, unweighted intersections, ACS margins of error.", { x: 0.6, y: 5.1, w: 12.1, h: 0.9, fontSize: 16, color: "1B1F24" });
s.addNotes("Feedback #10: we describe modeled potential access, not individual barriers. Only aggregate public data are used; no individual data.");

// ---------- 18. conclusion ----------
s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Demo and wrap-up" });
s.addText("Conclusions and next steps", { placeholder: "title" });
s.addText([
  { text: `Only ${f0(S.pct_stops_within_half_mile)}% of bus stops are within a 10-minute walk of a pharmacy; NPUs P, G, Z, R and Y score lowest`, options: { bullet: true, breakLine: true } },
  { text: "Access gaps follow income and, more strongly, Atlanta's racial geography", options: { bullet: true, breakLine: true } },
  { text: "Frequency helps; siting and delivery are needed to close the gap", options: { bullet: true, breakLine: true } },
  { text: "Next: GTFS time-based access, licensed-pharmacy data, vehicle/age/disability measures", options: { bullet: true } },
], { placeholder: "body" });
s.addNotes("Summarize: objectives met with the revisions the instructor requested. Point to the future work.");

// ---------- 19. thanks ----------
s = content("Demo and wrap-up", "Team contributions and questions");
[["Jonathan Musselwhite", "GTFS and network modeling, path verification, repository, dashboard"],
 ["Olawumi O. Oladapo", "ACS acquisition and cleaning, unit-of-analysis choice, NPU roll-up, visualization"],
 ["Amleset Abrhale", "Index construction, statistics, sensitivity checks, clustering, scenario, evaluation"]]
  .forEach(([n, d], i) => {
    card(s, 0.6 + i * 4.1, 1.6, 3.8, 3.0, `team${i}`);
    text(s, n, { x: 0.85 + i * 4.1, y: 1.8, w: 3.3, h: 0.5, fontSize: 18, bold: true, color: NAVY });
    text(s, d, { x: 0.85 + i * 4.1, y: 2.4, w: 3.3, h: 2.0, fontSize: 15 });
  });
text(s, "Questions?", { x: 0.6, y: 5.0, w: 12.1, h: 0.8, fontSize: 36, bold: true, color: ORANGE, fontFace: "Cambria" });
text(s, "github.com/FlippingBinary/DATA-404-01", { x: 0.6, y: 5.85, w: 12.1, h: 0.5, fontSize: 16, color: MUTED });
s.addNotes("All members contributed to the dashboard, the report and this presentation. Confirm these roles match actual work before presenting.");

(async () => {
  const out = path.join(__dirname, "DATA404_Final_Presentation_Pharmacy_Transit_Access.pptx");
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote", out);
})();
