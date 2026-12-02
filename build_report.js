const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, ImageRun,
  Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle, LevelFormat,
  PageBreak, Footer, PageNumber, TabStopType,
} = require("docx");

const FIG = path.join(__dirname, "..", "figures");
const FONT = "Calibri";
const INK = "191919", INK2 = "555555", RULE = "BFBFBF", HEAD = "1F3B5C";

// ---------- helpers ----------
function runs(text, base = {}) {
  // **bold** and _italic_ markup
  const out = [];
  const re = /(\*\*[^*]+\*\*|~[^~]+~)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true, ...base }));
    else out.push(new TextRun({ text: t.slice(1, -1), italics: true, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}
const P = (t, o = {}) => new Paragraph({ children: runs(t), spacing: { after: 120, line: 264 }, alignment: AlignmentType.JUSTIFIED, ...o });
const H1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const H2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const B = (t) => new Paragraph({ numbering: { reference: "bul", level: 0 }, children: runs(t), spacing: { after: 60, line: 252 } });
const N = (t) => new Paragraph({ numbering: { reference: "num", level: 0 }, children: runs(t), spacing: { after: 60, line: 252 } });

function pngSize(file) {
  const b = fs.readFileSync(file);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
}
let figNo = 0;
function figure(name, widthIn, caption) {
  const f = path.join(FIG, name);
  const { w, h } = pngSize(f);
  const wpx = widthIn * 96, hpx = wpx * h / w;
  const m = caption.match(/^(A\d+)\. (.*)$/);
  let label;
  if (m) { label = `Figure ${m[1]}. `; caption = m[2]; } else { figNo += 1; label = `Figure ${figNo}. `; }
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 60 },
      children: [new ImageRun({ type: "png", data: fs.readFileSync(f), transformation: { width: wpx, height: hpx },
        altText: { title: caption, description: caption, name } })],
    }),
    new Paragraph({
      alignment: AlignmentType.LEFT, spacing: { after: 180 },
      children: [new TextRun({ text: label, bold: true, size: 18, color: INK2 }), ...runs(caption, { size: 18, color: INK2 })],
    }),
  ];
}
let tabNo = 0;
function table(caption, headers, rows, widthsIn, opts = {}) {
  const tm = caption.match(/^(A\d+)\. (.*)$/);
  let tlabel;
  if (tm) { tlabel = `Table ${tm[1]}. `; caption = tm[2]; } else { tabNo += 1; tlabel = `Table ${tabNo}. `; }
  const tw = widthsIn.reduce((a, b) => a + b, 0) * 1440;
  const cw = widthsIn.map((w) => Math.round(w * 1440));
  const border = { style: BorderStyle.SINGLE, size: 4, color: RULE };
  const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
  const mk = (txt, i, header) => new TableCell({
    width: { size: cw[i], type: WidthType.DXA },
    shading: header ? { type: ShadingType.CLEAR, color: "auto", fill: "E8EEF5" } : undefined,
    margins: { top: 50, bottom: 50, left: 90, right: 90 },
    borders: { top: border, bottom: border, left: none, right: none },
    children: [new Paragraph({
      alignment: i === 0 || opts.leftAll ? AlignmentType.LEFT : AlignmentType.CENTER,
      children: runs(String(txt), { size: 18, bold: header || undefined }),
    })],
  });
  return [
    new Paragraph({ keepNext: true, spacing: { before: 120, after: 60 },
      children: [new TextRun({ text: tlabel, bold: true, size: 18, color: INK2 }), ...runs(caption, { size: 18, color: INK2 })] }),
    new Table({
      width: { size: tw, type: WidthType.DXA }, columnWidths: cw,
      rows: [new TableRow({ tableHeader: true, children: headers.map((h, i) => mk(h, i, true)) }),
        ...rows.map((r) => new TableRow({ cantSplit: true, children: r.map((c, i) => mk(c, i, false)) }))],
    }),
    new Paragraph({ spacing: { after: 120 }, children: [] }),
  ];
}
const pageBreak = () => new Paragraph({ children: [new PageBreak()] });

// ---------- content ----------
const S = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "results", "stats.json")));
const f1 = (x) => Number(x).toFixed(1), f2 = (x) => Number(x).toFixed(2), f0 = (x) => Math.round(Number(x)).toLocaleString("en-US");
const pv = (p) => (p < 0.001 ? "< 0.001" : `= ${p.toFixed(3)}`);
const C = S.correlations, M1 = S.ols_m1, M2 = S.ols_m2, M3 = S.ols_m3, SE = S.sensitivity, PW = S.pop_weighted;
const SC = S.scenario.headway_30;

const title = [
  new Paragraph({ spacing: { before: 2400, after: 200 }, alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: "Pharmacy Access by Transit in Atlanta", font: FONT, size: 52, bold: true, color: HEAD })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 600 },
    children: [new TextRun({ text: "A Neighborhood-Level Pharmacy Transit Accessibility Index and Its Relationship to Income and Race", size: 28, color: INK2 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 }, children: [new TextRun({ text: "Final Project Report — Project 3: AI-Powered Urban Mobility, Transportation Access & Social Equity Platform", size: 22 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 600 }, children: [new TextRun({ text: "DATA 404 – Advanced Python for AI & Data Science", size: 22, bold: true })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 }, children: [new TextRun({ text: "Team members", size: 22, bold: true })] }),
  ...["Amleset Abrhale", "Jonathan Musselwhite", "Olawumi O. Oladapo"].map((n) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 40 }, children: [new TextRun({ text: n, size: 22 })] })),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 600, after: 80 }, children: [new TextRun({ text: "Submitted December 4, 2026", size: 22 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Repository: https://github.com/FlippingBinary/DATA-404-01", size: 20, color: INK2 })] }),
  pageBreak(),
];

const abstract = [
  H1("Abstract"),
  P(`Pharmacies are among the most frequently used points of health care, yet residents without a car can reach them only on foot or by MARTA. This project measures **modeled potential access** to pharmacies by walking, bus and rail for all 103 Neighborhood Statistical Areas (NSAs) in the City of Atlanta (${f0(S.total_pop)} residents, 25 NPUs), and asks how access relates to income and race. We combined MARTA's GTFS schedule network, ${S.n_pharmacies_clean} OpenStreetMap pharmacies (after cleaning), the OpenStreetMap walking network and 2024 American Community Survey (ACS) estimates. Shortest-path distances were computed from every street intersection, not from one centroid per area. A four-component Pharmacy Transit Accessibility Index was built from access variables only; vulnerability was profiled separately. Only ${f0(S.pct_stops_within_half_mile)}% of the city's ${f0(S.n_stops_in_city)} bus stops are within a 10-minute walk of a pharmacy. Access is strongly patterned: Southside NSAs average a ${f1(PW.Southside.walk_avg_mi)}-mile walk versus ${f1(PW["North/East/Central"].walk_avg_mi)} miles in the north, east and center. The index correlates with median income (Spearman ρ = ${f2(C.med_hh_income_2024.spearman)}) and, more strongly, with the Black share of residents (ρ = ${f2(C.pct_nh_black_2024.spearman)}). The lowest-access fifth of NSAs is home to ${f0(S.share_in_lowest_quintile.black)}% of Black residents but ${f0(S.share_in_lowest_quintile.white)}% of White residents. Rankings were stable under 1,000 alternative weightings. A frequency scenario shows that doubling bus service cuts modeled trips by about 22 minutes but does not close the gap, which points to pharmacy siting and delivery as complementary levers.`),
];

const intro = [
  H1("1. Introduction and Problem Definition"),
  H2("1.1 Background and motivation"),
  P(`For households without a vehicle, MARTA is often the only practical way to reach a pharmacy. Pharmacies fill prescriptions for chronic conditions, give vaccinations and dispense naloxone and contraception, and pharmacist-led services are expanding. National research documents **pharmacy deserts**: neighborhoods where the nearest pharmacy is more than a mile away, or more than half a mile in low-income areas with many households without cars. In the 30 largest U.S. cities these deserts are concentrated in Black and Hispanic/Latino neighborhoods, which also see more closures (Guadamuz et al., 2021; Qato et al., 2014). Since 2023, closures by large chains have accelerated, and Rite Aid closed all of its remaining stores in October 2025 (Retail TouchPoints, 2025). Atlanta's Westside and Southside are often described as underserved, but there is no public, neighborhood-level, transit-aware measure of pharmacy access for the city.`),
  H2("1.2 Problem statement and research questions"),
  P(`Following instructor feedback, we narrowed the proposal's broad "healthcare facility" scope to **pharmacies**, a single, comparable service type. We define the outcome precisely: ~pharmacy transit accessibility is the ease with which residents of an area can reach the nearest pharmacy on foot or by MARTA, measured as street-network walking distance and modeled bus/rail trip distance from every street intersection in the area, plus the share of the area's bus stops within a 10-minute walk (0.5 mile) of a pharmacy.~ The research questions are:`),
  N("**RQ1.** Which Atlanta neighborhoods (NSAs, rolled up to NPUs) have the most limited walking and MARTA access to pharmacies, and how do they compare with the citywide average?"),
  N("**RQ2.** Are communities with lower income, and communities of color, systematically associated with lower pharmacy transit accessibility?"),
  N("**RQ3.** How would accessibility change under a narrow, controlled service scenario: doubling bus frequency for the lowest-access neighborhoods?"),
  H2("1.3 Objectives, users and scope"),
  P(`Objectives: (1) build a reproducible, transparent accessibility index from access variables only; (2) characterize vulnerability separately, from income and race; (3) test their relationship with simple, well-diagnosed statistics; (4) assess the index's robustness and face validity; (5) deliver an interactive dashboard. Intended users are Atlanta City Council members, the Mayor's Office and City Planning, MARTA service planners, Fulton and DeKalb public-health staff, and community advocates. Possible uses include prioritizing pharmacy-access interventions (siting incentives, delivery, mobile pharmacy days), framing transit-equity grant applications, and guiding outreach. Scope: the City of Atlanta's 103 NSAs, with pharmacies anywhere within about 10 km of the city counted as destinations. Fixed-route bus and rail only.`),
  H2("1.4 Changes from the proposal"),
  ...table("Changes from the proposal and why we made them.",
    ["Proposal", "Final implementation", "Reason"],
    [
      ["All healthcare facilities", "Pharmacies only", "Feedback #5: facility types are not equivalent; one clean type"],
      ["Vulnerability inside the index", "Separate access index and vulnerability profile", "Feedback #1: avoids building the relationship into the outcome"],
      ["NPU population-weighted centroid", "Every intersection in each of 103 NSAs; NPU = population-weighted roll-up", "Feedback #4 (preferred approach); n = 102 gives power that n = 25 lacks"],
      ["Poverty, vehicles, age, disability", "Income and race (ACS 2024 at NSA level)", "Team decision; the other variables were not in our extract (see 6.3)"],
      ["\"Validated\" index", "Robustness and face-validity assessment", "Feedback #2"],
      ["New-route scenarios", "Doubled frequency on existing service", "Feedback #9: narrower, feasible"],
      ["Travel time (10-min threshold)", "Network distance; time only in the scenario", "GTFS frequencies were not modeled; distance is what we measured"],
    ], [1.75, 2.35, 2.4]),
];

const data = [
  H1("2. Data Sources and Data Engineering"),
  H2("2.1 Datasets"),
  ...table("Datasets used. All are public; acquisition is scripted in the repository.",
    ["Dataset", "Source and acquisition", "Records / coverage", "Key variables"],
    [
      ["MARTA GTFS static feed", "itsmarta.com zip, cached (requests)", `${f0(S.n_stops_in_city)} bus stops in city NSAs; all bus and rail routes`, "stops, trips, stop_times, shapes, route_type"],
      ["Pharmacies", "OpenStreetMap via Overpass API (amenity/healthcare = pharmacy, shop = chemist), metro bounding box", `${S.n_pharmacy_features_raw} features → ${S.n_pharmacies_clean} after cleaning`, "name, OSM id, dispensing, location"],
      ["Walk network", "OpenStreetMap via osmnx, network_type = walk, metro bounding box", "All walkable streets; intersections = nodes with 3+ segments", "edge length (m)"],
      ["ACS 2024 race/ethnicity and income", "Atlanta Regional Commission ArcGIS FeatureServer, NSA layer (16)", "103 NSAs; 2020–2024 five-year estimates", "population, 8 race shares, median HH income (+MOE), per-capita income, % HH < $35k"],
      ["MARTA_Stops (ArcGIS)", "ArcGIS REST query (collect_data.py)", `${f0(S.arcgis_stop_records)} records (service cap)`, "stop location, 23 geography codes"],
    ], [1.25, 2.0, 1.6, 1.65]),
  H2("2.2 Unit of analysis"),
  P(`collect_data.py tagged MARTA stops with the codes of 23 ACS geographies to compare granularities (the granularity_overview table). Census tracts are finest (231 matched) but do not nest in NPUs. NPUs (25) are too few for regression, as the instructor noted. **NSAs** nest exactly inside NPUs (NSA "I03" lies in NPU I), have ACS estimates published directly for 2024, and give n = 103. The analysis therefore runs at NSA level, and NPU results are population-weighted roll-ups.`),
  H2("2.3 Cleaning, integration and quality checks"),
  B(`**Pharmacy de-duplication.** Some stores are mapped twice in OSM, as a node and as a building outline. Same-brand features less than 60 m apart were merged (${S.n_duplicates_removed} removed). Nearest-pharmacy distances are unaffected by duplicates; counts are inflated, which is one reason the index relies on distances.`),
  B(`**Mis-tagged feature.** "${S.non_pharmacy_names[0]}" carried a shop = chemist tag and was removed. No NSA's modeled nearest pharmacy was this feature.`),
  B(`**Stale listings.** ${S.n_rite_aid_listed} Rite Aid locations remain in OSM although the chain closed nationwide in 2025. Four NSAs (${S.nsa_referencing_rite_aid.join(", ")}) reference a Rite Aid in at least one model column. Their access is therefore probably overstated, and we flag them rather than silently re-running the network model.`),
  B(`**Record cap.** The ArcGIS MARTA_Stops endpoint returns at most 2,000 records, and collect_data.py does not page through results, so the extract is incomplete. We used the GTFS feed (all stops) for analysis and the ArcGIS extract only for map coordinates.`),
  B(`**Missing and suppressed ACS values.** Median household income is suppressed for ${S.missing_med_income.slice(0, 2).join(" and ")} (high-income areas) and missing for ${S.zero_pop_nsa[0]} (zero population). We did not impute: the economic vulnerability score averages whichever of its three income components are available, and the zero-population NSA is excluded from population analyses (n = ${S.n_analysis}). Race shares were checked to sum to about 100% in every populated NSA.`),
  B(`**No bus stop inside the NSA.** ${S.nsa_without_bus_stops.join(", ")} contain no bus stop. Their 10-minute-stop share is set to 0, meaning no stop-based access from inside the NSA.`),
  B(`**Time alignment.** The analysis reflects MARTA's scheduled service as of fall 2026 (the published feed's effective date is August 22, 2026), OSM as downloaded in fall 2026, and ACS 2024 five-year estimates describing 2020–2024. These do not describe a single moment in time.`),
  H2("2.4 Feature engineering"),
  P(`From the network outputs we derived, for each NSA: average, best and worst walking distance over all intersections; average bus- and rail-trip distance over all intersections; the share of its bus stops within 0.5 mile of a pharmacy; stops per 1,000 residents; and the within-NSA spread (worst minus best walk). For a geographic control we estimated each NSA's distance to downtown (Five Points), using the mean location of the pharmacies its model rows reference. Against stop-based locations available for 50 NSAs, this proxy agrees closely (r = ${f2(S.location_proxy_validation_r)}, mean absolute error ${f2(S.location_proxy_validation_mae_mi)} mi). We also built an economic vulnerability score: the mean of z-scores of −log median household income, −log per-capita income, and the share of households earning under $35,000.`),
];

const method = [
  H1("3. Methodology and System Implementation"),
  H2("3.1 System architecture"),
  P(`Figure 1 shows the implemented workflow. It follows the proposal's architecture and adds a data-quality layer between integration and analysis, as the instructor suggested. Stage 1 (analyze_pharmacies.py) runs the network models and caches every download. Stages 2–4 (build_index.py, make_figures.py, dashboard/app.py) run offline from the cached tables, which makes the live demonstration reliable.`),
  ...figure("fig01_architecture.png", 6.3, "Implemented end-to-end workflow, from public data to dashboard."),
  H2("3.2 Network modeling"),
  P(`**Walking.** The OSM walk network was converted to an undirected graph, and disconnected street islands (artifacts of the extract) were bridged to the main network by straight-line edges. Pharmacies were snapped to their nearest node, and a single labeled multi-source Dijkstra search assigned every node its walking-nearest pharmacy and distance. **Transit.** For bus and for rail separately, ride edges join consecutive stops on each GTFS trip and are weighted by along-route distance from shapes.txt. Walking-transfer edges join distinct stops within 0.25 mile. A layered graph caps trips at two transfers, so chains of walking hops cannot substitute for riding. A trip consists of a walk of up to 0.25 mile to a stop, the ride, and a walk to the pharmacy. One backward multi-source search labels every stop with its best trip. Each intersection then takes the best trip available from the stops it can walk to. verify_paths.py prints full itineraries for spot checks.`),
  H2("3.3 Pharmacy Transit Accessibility Index"),
  P(`The index uses **access variables only**: (1) average walking distance, (2) average bus-trip distance and (3) average rail-trip distance, each averaged over all intersections in the NSA, plus (4) the share of bus stops within a 10-minute walk of a pharmacy. Each variable is z-scored and oriented so that higher means better access. The four are averaged with **equal weights** and rescaled to 0–100, where 0 is the lowest-access NSA in the city and 100 the highest. The scale is relative, not an absolute standard. Equal weighting was chosen for interpretability in a public-facing tool. As an alternative, weights proportional to the first principal component's loadings (PCA) were computed. The components hang together well (Cronbach's α = ${f2(S.cronbach_alpha)}; PC1 explains ${f0(S.pca_explained[0] * 100)}% of variance). The resulting PCA weights (${Object.values(S.pca_weights).map(f2).join(", ")}) are close to equal, so the two methods barely disagree.`),
  H2("3.4 Vulnerability profile and relationship analysis"),
  P(`Vulnerability is a **separate construct**, measured with income (median household income, per-capita income, % of households under $35,000 and the composite economic vulnerability score) and race/ethnicity (% non-Hispanic Black, White and Hispanic). Relationships are assessed with (a) Spearman rank correlations with Holm correction across the seven tests; (b) a deliberately small OLS model, ~Index = β0 + β1·EconVulnerability + β2·DistanceToDowntown~, with standardized predictors and HC3 heteroskedasticity-robust standard errors, plus a third model adding % Black; and (c) Mann–Whitney and Kruskal–Wallis tests comparing parts of the city. Diagnostics: variance inflation factors (VIFs), the Breusch–Pagan test, Shapiro–Wilk on residuals, and Cook's distance. The **Westside** (NPUs G, H, I, J, K, L, T) and **Southside** (P, Q, R, S, V, X, Y, Z) groupings are team-defined, for the proposal's success criterion.`),
  H2("3.5 Robustness, clustering and scenario"),
  P(`**Robustness assessment:** PCA weighting; dropping each component in turn; 1,000 random weight vectors drawn from a flat Dirichlet distribution; and a centroid-only version built from a single representative point per NSA. For each we report the Spearman correlation with the baseline ranking and how many of the 10 lowest-access NSAs it retains. **Clustering:** k-means on the four standardized components for k = 2–6, choosing the most bootstrap-stable k among those whose silhouette is within 0.02 of the best. **Scenario:** a door-to-door bus trip time to the pharmacy nearest each NSA's representative point is estimated as walk at 3 mph + ride at an assumed 12 mph + half a headway of waiting per boarding. Baseline headway is 30 minutes. In the lowest-access quartile of NSAs, frequency is doubled (15-minute headway); results are also reported for baseline headways of 20 and 45 minutes. Headways are assumptions, not GTFS-derived frequencies.`),
];

const T = S.tier_table;
const results = [
  H1("4. Exploratory Data Analysis and Results"),
  H2("4.1 Distributions"),
  P(`Pharmacies are scarce at neighborhood scale: ${S.pharmacy_free_nsa} of 103 NSAs (${f0(S.pharmacy_free_pop)} residents) contain no pharmacy, and in ${S.walk_avg_over_1mi_nsa} NSAs (${f0(S.walk_avg_over_1mi_pop)} residents) the average intersection is more than a mile's walk from the nearest one. At the stop level (Figure 2), the median bus stop is ${f2(S.stop_walk_median_mi)} miles from a pharmacy. Only ${f1(S.pct_stops_within_half_mile)}% of stops are within a 10-minute walk, and ${f1(S.pct_stops_beyond_2_mile)}% are more than two miles away. Figure 3 shows a clear geographic gradient across walking, bus and rail. Rail adds little for most NSAs: average rail-trip distances (median 2.4 mi) exceed walking distances, because stations are sparse relative to pharmacies.`),
  ...figure("fig03_stop_walk_hist.png", 4.9, "Street-network walking distance from each of the city's bus stops to its nearest pharmacy."),
  ...figure("fig02_distance_by_region.png", 6.0, "Average distance to the nearest pharmacy over all intersections in each NSA, by mode and part of the city."),
  H2("4.2 Where access is limited (RQ1)"),
  P(`Population-weighted, the citywide index is ${f1(PW.citywide.access_index)}. NSAs in the north, east and center average ${f1(PW["North/East/Central"].access_index)} (0.83-mile average walk), the Westside ${f1(PW.Westside.access_index)} (${f2(PW.Westside.walk_avg_mi)} mi) and the Southside ${f1(PW.Southside.access_index)} (${f2(PW.Southside.walk_avg_mi)} mi). The difference between the three areas is significant (Kruskal–Wallis H = ${f1(S.kruskal_region.H)}, p < 0.001). The median Westside/Southside NSA scores ${f1(S.mw_west_south_vs_rest.median_a)}, against ${f1(S.mw_west_south_vs_rest.median_b)} for the rest of the city (Mann–Whitney p < 0.001, rank-biserial r = ${f2(S.mw_west_south_vs_rest.rank_biserial)}), which answers the proposal's success criterion. The five lowest NPUs are ${S.npu_bottom5.map((d) => `${d.npu_label.replace("NPU ", "")} (${f0(d.access_index)})`).join(", ")} (Figure 4). The pattern is not uniform, however: NPU T on the Westside ranks third, served by West End pharmacies and a Walmart, while NPU D in the northwest ranks low. The ten lowest NSAs (${S.nsa_bottom10.map((d) => d.nsa_name.replace("NSA ", "")).join(", ")}) have no bus stop within a 10-minute walk of a pharmacy, and average walks of 2.5–3.0 miles.`),
  ...figure("fig05_npu_index.png", 4.1, "Population-weighted Pharmacy Transit Accessibility Index by NPU, colored by part of the city."),
  H2("4.3 Relationship with income and race (RQ2)"),
  P(`Every vulnerability variable is associated with access in the expected direction, and all survive Holm correction (p < 0.001; Figure 5). The index rises with median income (ρ = ${f2(C.med_hh_income_2024.spearman)}) and per-capita income (ρ = ${f2(C.per_capita_income_2024.spearman)}), falls with the share of households under $35,000 (ρ = ${f2(C.pct_hh_income_under_35k_2024.spearman)}) and the economic vulnerability score (ρ = ${f2(C.econ_vulnerability.spearman)}), and falls most steeply with the Black share of residents (ρ = ${f2(C.pct_nh_black_2024.spearman)}). At the coarser NPU level (n = 25) the race association holds (ρ = ${f2(S.npu_spearman_black.rho)}, p < 0.001), but the income association is borderline (ρ = ${f2(S.npu_spearman_income.rho)}, p = ${f2(S.npu_spearman_income.p)}). This illustrates the instructor's caution about statistical power with 25 NPUs.`),
  ...figure("fig08_correlation_heatmap.png", 5.0, "Spearman correlations between access measures and the vulnerability profile (n = 102 populated NSAs). Blue = positive, red = negative."),
  ...table("OLS models of the accessibility index (0–100). Predictors are standardized (per 1 SD). HC3 robust standard errors in parentheses; n = 102.",
    ["Predictor", "Model 1", "Model 2 (primary)", "Model 3"],
    [
      ["Economic vulnerability", `${f1(M1.coef.z_vuln)} (${f1(M1.se_hc3.z_vuln)})***`, `${f1(M2.coef.z_vuln)} (${f1(M2.se_hc3.z_vuln)})***`, `+${f1(M3.coef.z_vuln)} (${f1(M3.se_hc3.z_vuln)})*`],
      ["Distance to downtown", "—", `${f1(M2.coef.z_dist)} (${f1(M2.se_hc3.z_dist)})***`, `${f1(M3.coef.z_dist)} (${f1(M3.se_hc3.z_dist)}) †`],
      ["% Black (non-Hispanic)", "—", "—", `${f1(M3.coef.z_black)} (${f1(M3.se_hc3.z_black)})***`],
      ["R² / adjusted R²", `${f2(M1.r2)} / ${f2(M1.adj_r2)}`, `${f2(M2.r2)} / ${f2(M2.adj_r2)}`, `${f2(M3.r2)} / ${f2(M3.adj_r2)}`],
      ["Max VIF", "1.00", f2(Math.max(...Object.values(M2.vif))), f2(Math.max(...Object.values(M3.vif)))],
      ["Breusch–Pagan p", f2(M1.breusch_pagan_p), f2(M2.breusch_pagan_p), f2(M3.breusch_pagan_p)],
    ], [2.0, 1.4, 1.7, 1.4]),
  P(`Significance: *** p < 0.001, * p < 0.05, † p = ${f2(M3.p.z_dist)}.`, { spacing: { after: 120 }, children: runs(`Significance: *** p < 0.001, * p < 0.05, † p = ${f2(M3.p.z_dist)}.`, { size: 18, color: INK2 }) }),
  P(`In the primary model, a one-standard-deviation increase in economic vulnerability is associated with an index **${f1(Math.abs(M2.coef.z_vuln))} points lower** (95% CI ${f1(M2.ci95.z_vuln[0])} to ${f1(M2.ci95.z_vuln[1])}), holding distance to downtown constant. That is about 0.4 SD of the index, a practically meaningful gap. Together the two predictors explain ${f0(M2.r2 * 100)}% of the variation. Diagnostics are acceptable: VIF ≈ 1, no heteroskedasticity detected (Breusch–Pagan p = ${f2(M2.breusch_pagan_p)}), and no influential points (max Cook's D = ${f2(M2.max_cooks_d)}). Residuals deviate mildly from normality (Shapiro–Wilk p = ${f2(M2.shapiro_p_resid)}), which is why we report HC3 errors alongside the rank-based tests. The result is unchanged with the PCA-weighted index as the outcome (β = ${f1(S.ols_m2_pca_outcome.coef.z_vuln)}, R² = ${f2(S.ols_m2_pca_outcome.r2)}). **Model 3 needs careful reading.** Once % Black is added, it dominates (β = ${f1(M3.coef.z_black)}), R² rises to ${f2(M3.r2)}, and the income coefficient reverses sign. Income and race are correlated (VIF ≈ 4), so the model cannot cleanly separate them. The descriptive conclusion is that, in Atlanta, **the pharmacy-access gap follows the city's racial geography more closely than income alone**. Majority-Black NSAs have a median index of ${f1(S.mw_majority_black.median_a)}, versus ${f1(S.mw_majority_black.median_b)} elsewhere (p < 0.001). The Westside/Southside grouping and the majority-Black grouping overlap almost completely (${S.crosstab_ws_vs_majority_black.both + S.crosstab_ws_vs_majority_black.neither} of 102 NSAs classified the same way), so geography and race cannot be distinguished with these data.`),
  ...figure("fig06_index_vs_income.png", 4.4, "Accessibility index versus median household income, by whether the NSA is majority-Black."),
  P(`Figure 7 expresses the disparity in people. The lowest-access quintile holds ${f1(S.share_in_lowest_quintile.all)}% of the city's residents but **${f1(S.share_in_lowest_quintile.black)}% of its Black residents**, compared with ${f1(S.share_in_lowest_quintile.white)}% of White, ${f1(S.share_in_lowest_quintile.hisp)}% of Hispanic and ${f1(S.share_in_lowest_quintile.asian)}% of Asian residents. Its residents are 88% Black, and the median NSA in this quintile has a median household income of $${f0(T[0].med_income)}, versus $${f0(T[4].med_income)} in the top quintile.`),
  ...figure("fig07_quintile_composition.png", 4.6, "Racial and ethnic composition of residents in each accessibility quintile."),
  H2("4.4 Robustness and face validity"),
  P(`The index is robust to how it is weighted (Figure 8). PCA weights give an almost identical ranking (ρ = ${f2(SE.pca.spearman)}; 10 of the 10 lowest NSAs retained). Dropping any one component keeps ρ between ${f2(SE.drop_rail_avg_mi.spearman)} and ${f2(SE.drop_bus_avg_mi.spearman)}, retaining 7–10 of the lowest 10. Across 1,000 random weightings the median ρ is ${f2(SE.random_weights.spearman_median)} (5th percentile ${f2(SE.random_weights.spearman_p05)}), and a median ${f0(SE.random_weights.bottom_quintile_retained_median * 100)}% of the lowest-quintile NSAs stay in the lowest quintile. P01, Z05 and P06 are in the bottom 10 in 98–100% of draws. The **centroid model** agrees with the multi-origin ranking overall (ρ = ${f2(SE.centroid_model.spearman)}) but shares only ${SE.centroid_model.bottom10_overlap} of the 10 lowest NSAs. Within-NSA walking distances span a median of ${f2(SE.centroid_model.median_walk_spread_mi)} miles from best to worst intersection, and more than 2 miles in ${SE.centroid_model.n_nsa_spread_gt_2mi} NSAs (Appendix Figure A3). This confirms the instructor's concern that a single centroid hides large differences inside an area. **Face validity:** the lowest-scoring areas (NPUs P, R, Y, Z and G on the south and west sides) match the parts of the city that local reporting and national research describe as pharmacy-poor (Guadamuz et al., 2021; Section 1.1). We present this as reasonable correspondence with external information, not as validation against a gold standard.`),
  ...figure("fig09_sensitivity.png", 6.0, "Sensitivity of the index to weighting: rank agreement under 1,000 random weight sets (left) and retention of the 10 lowest-access NSAs under alternative constructions (right)."),
  H2("4.5 Accessibility profiles (clustering)"),
  P(`k = 2, 3 and 4 have nearly identical silhouettes (0.41–0.42), but k = 3 is clearly the most stable under bootstrap resampling (adjusted Rand index ${f2(S.cluster_bootstrap_ari["3"])} versus ${f2(S.cluster_bootstrap_ari["2"])} for k = 2 and ${f2(S.cluster_bootstrap_ari["4"])} for k = 4; Appendix Figure A4). Its three groups are easy to interpret (Table 4). We use clusters only as descriptive profiles for the dashboard. Silhouettes around 0.4 indicate moderately separated groups, not sharply distinct types.`),
  ...table("Accessibility profiles from k-means (k = 3). Distances are cluster means; income is the median of NSA medians.",
    ["Profile", "NSAs", "Residents", "Walk (mi)", "Bus (mi)", "Stops ≤10 min", "% Black", "Median income"],
    ["High access", "Moderate access", "Pharmacy-access gap"].map((nm) => {
      const c = S.cluster_profiles.find((d) => d.access_cluster === nm);
      return [nm, c.n, f0(c.pop), f2(c.walk), f2(c.bus), `${f0(c.stops10)}%`, `${f0(c.black)}%`, `$${f0(c.income)}`];
    }), [1.55, 0.5, 0.85, 0.7, 0.65, 0.85, 0.65, 0.85]),
  H2("4.6 Frequency scenario (RQ3)"),
  P(`The target group is the ${S.scenario_n_target} lowest-access NSAs (${f0(S.scenario_target_pop)} residents, ${f0(S.scenario_target_pct_black_popw)}% Black). Doubling bus frequency for them cuts the median modeled trip from ${f0(SC.median_min_target_base)} to ${f0(SC.median_min_target_scen)} minutes. The share of their residents with a trip of 60 minutes or less rises from ${f0(SC.target_pop_within_60_base_pct)}% to ${f0(SC.target_pop_within_60_scen_pct)}%, and within 45 minutes from ${f0(SC.target_pop_within_45_base_pct)}% to ${f0(SC.target_pop_within_45_scen_pct)}% (Figure 9). However, **no target NSA reaches a 30-minute trip** under the 30-minute baseline, and only ${f0(S.scenario.headway_20.target_pop_within_30_scen_pct)}% do even if the baseline headway is 20 minutes. Frequency reduces waiting, but the binding constraint is **distance**: these neighborhoods average 2.5+ miles from any pharmacy. Service changes would therefore work best alongside pharmacy siting incentives, home delivery or mobile pharmacy services.`),
  ...figure("fig12_scenario.png", 3.7, "Modeled bus trip to the nearest pharmacy for the lowest-access quartile of NSAs: baseline (30-minute headway) versus doubled frequency (15-minute headway)."),
];

const viz = [
  H1("5. Visualization and Interactive System"),
  P(`Charts use one sequential blue for magnitude, a colorblind-checked three-color palette for parts of the city, and a diverging scale for correlations. The **Streamlit dashboard** (dashboard/app.py, built with Plotly) has five tabs. (1) ~NPU overview~: population-weighted index by NPU, filterable by part of the city. (2) ~Neighborhood explorer~: the 15 lowest-access NSAs, plus a profile of any selected NSA showing its best, average and worst walking distance and its income and race profile. (3) ~Equity~: an interactive version of Figure 6, with live correlations. (4) ~Scenario~: sliders for baseline headway, bus speed, frequency multiplier, target share and time threshold, recomputing Figure 9 and the headline metric instantly. (5) ~Map and data notes~: stops shaded by walking distance with pharmacies overlaid (Appendix Figure A1), data caveats, and a CSV download. **Weight sliders** in the sidebar let users re-weight the index and watch NSAs move. This makes the weighting assumptions open to users' own testing, as the proposal promised.`),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 120 },
    border: { top: { style: BorderStyle.DASHED, size: 6, color: RULE }, bottom: { style: BorderStyle.DASHED, size: 6, color: RULE }, left: { style: BorderStyle.DASHED, size: 6, color: RULE }, right: { style: BorderStyle.DASHED, size: 6, color: RULE } },
    children: [new TextRun({ text: "[Insert dashboard screenshots here: NPU overview tab and Scenario tab]", italics: true, color: INK2 })] }),
];

const discussion = [
  H1("6. Discussion: Social Impact, Ethics and Limitations"),
  H2("6.1 Interpretation and potential impact"),
  P(`The findings identify a concentrated, persistent geography of limited pharmacy access on Atlanta's south and west sides, which falls heaviest on Black residents. For planners, the NSA ranking and cluster profiles give a defensible shortlist for intervention: the "pharmacy-access gap" profile covers 27 NSAs and about ${f0(S.cluster_profiles.find((d) => d.access_cluster === "Pharmacy-access gap").pop / 1000)},000 residents. For public health and pharmacy partners, the NSAs with the longest walks are natural candidates for delivery programs, mobile pharmacy days or siting incentives. The index can be re-run as closures occur.`),
  H2("6.2 What the analysis can and cannot conclude"),
  P(`**Supported by the data:** where modeled walking and transit distances to the nearest listed pharmacy are long; that these distances are significantly associated with lower income and a higher Black share of residents; and that the ranking does not depend on how the index is weighted. **Not supported:** that residents actually travel to the nearest pharmacy, use MARTA, miss prescriptions, or suffer worse health because of distance. That income or race ~causes~ low access: the analysis is cross-sectional and correlational. Or that any individual faces a specific barrier. Policy suggestions in 6.1 and 7 are the team's interpretations, not direct findings.`),
  H2("6.3 Data and methodological limitations"),
  B("**Pharmacy listings** come from volunteer-maintained OSM and include known stale entries (Rite Aid) and possibly missing independents. Opening hours, drive-through-only service and insurance acceptance are not modeled. A licensed-pharmacy registry (Georgia Board of Pharmacy) would be a stronger source."),
  B("**Distance, not time.** Network models measure distance. GTFS frequencies and schedules were not used, so the time-based scenario relies on assumed headways and speed. Results are illustrative."),
  B("**Equal treatment of intersections.** Intersection averages are not population-weighted within an NSA, so sparsely populated industrial or park areas count as much as dense blocks."),
  B("**Vulnerability scope.** Per the team's decision, vulnerability is limited to income and race. Vehicle availability, age 65+, disability and poverty, all relevant to dependence on transit, are left for future work."),
  B("**ACS uncertainty.** NSA estimates carry margins of error (for example, the median-income MOE is often ±$5,000–$30,000). Suppressed values were not imputed."),
  B("**Index scale** is relative to Atlanta's own NSAs; a score of 0 means the lowest in the city, not zero access. The Westside/Southside grouping is team-defined."),
  H2("6.4 Bias, fairness, privacy and responsible use"),
  P(`All results are published at NSA and NPU level using public aggregate data; no individual data are used. Low scores must be read as **evidence of unmet need that calls for investment**, never as a reason to cut service or as a judgment about a neighborhood. Reporting race-related disparities could reinforce stigma, so the dashboard frames results in terms of access gaps, not community deficits. Data incompleteness could bias results either way. Stale chain listings overstate access in some low-income areas, while missing independent pharmacies would understate it. We disclose every weighting and threshold decision, and the dashboard lets users change them.`),
];

const conclusion = [
  H1("7. Conclusion and Future Work"),
  P(`The project delivered an end-to-end, reproducible Python system: public-data ingestion, network modeling from every intersection, a transparent access-only index, a separate vulnerability profile, diagnosed statistics, robustness checks and an interactive dashboard. The original objectives were met, with the revisions the instructor requested. **Key findings:** (1) pharmacy access by foot and MARTA is limited for much of Atlanta: only ${f0(S.pct_stops_within_half_mile)}% of bus stops are within a 10-minute walk of a pharmacy; (2) the lowest-access NSAs cluster in NPUs P, G, Z, R and Y, and the Southside and Westside score well below the citywide average; (3) lower access is associated with lower income and, more strongly, with a higher Black share of residents; nearly a third of Black residents live in the lowest-access fifth of neighborhoods; (4) these conclusions hold under alternative weightings; (5) more frequent buses help but do not close the gap, because distance to the nearest pharmacy is the main constraint.`),
  P(`**Future work:** time-based access from GTFS schedules (e.g., r5py); licensed-pharmacy records with opening hours and closure tracking; population-weighted intersections; vehicle availability, age 65+ and disability in the vulnerability profile; siting and delivery scenarios; and separate indices for primary care and hospitals.`),
];

const refs = [
  "Atlanta Regional Commission. (2025). ACS 2024 Demographic: Race/Ethnicity and ACS 2024 Economic: Income, Neighborhood Statistical Area layer [ArcGIS FeatureServer]. https://opendata.atlantaregional.org",
  "Boeing, G. (2017). OSMnx: New methods for acquiring, constructing, analyzing, and visualizing complex street networks. Computers, Environment and Urban Systems, 65, 126–139.",
  "Guadamuz, J. S., Wilder, J. R., Mouslim, M. C., Zenk, S. N., Alexander, G. C., & Qato, D. M. (2021). Fewer pharmacies in Black and Hispanic/Latino neighborhoods compared with White or diverse neighborhoods, 2007–15. Health Affairs, 40(5), 802–811. https://doi.org/10.1377/hlthaff.2020.01699",
  "Hagberg, A., Schult, D., & Swart, P. (2008). Exploring network structure, dynamics, and function using NetworkX. Proceedings of the 7th Python in Science Conference, 11–15.",
  "Harris, C. R., et al. (2020). Array programming with NumPy. Nature, 585, 357–362.",
  "Hunter, J. D. (2007). Matplotlib: A 2D graphics environment. Computing in Science & Engineering, 9(3), 90–95.",
  "Locations and characteristics of pharmacy deserts in the United States: A geospatial study. (2024). Health Affairs Scholar, 2(4), qxae035. https://doi.org/10.1093/haschl/qxae035",
  "Long, J. S., & Ervin, L. H. (2000). Using heteroscedasticity consistent standard errors in the linear regression model. The American Statistician, 54(3), 217–224.",
  "MARTA. (2026). GTFS static feed (effective August 22, 2026). https://www.itsmarta.com/google_transit_feed/google_transit.zip",
  "McKinney, W. (2010). Data structures for statistical computing in Python. Proceedings of the 9th Python in Science Conference, 56–61.",
  "OpenStreetMap contributors. (2026). OpenStreetMap data via the Overpass API [Data set]. https://www.openstreetmap.org (ODbL).",
  "Pedregosa, F., et al. (2011). Scikit-learn: Machine learning in Python. Journal of Machine Learning Research, 12, 2825–2830.",
  "Plotly Technologies Inc. (2015). Collaborative data science. https://plot.ly; Streamlit Inc. (2024). Streamlit [Software]. https://streamlit.io",
  "Qato, D. M., Daviglus, M. L., Wilder, J., Lee, T., Qato, D., & Lambert, B. (2014). \"Pharmacy deserts\" are prevalent in Chicago's predominantly minority communities, raising medication access concerns. Health Affairs, 33(11), 1958–1965.",
  "Retail TouchPoints. (2025, October 6). Bankrupt Rite Aid closes last of its brick-and-mortar stores. https://www.retailtouchpoints.com",
  "U.S. Census Bureau. (2025). American Community Survey 2020–2024 5-year estimates. https://www.census.gov/programs-surveys/acs",
  "Virtanen, P., et al. (2020). SciPy 1.0: Fundamental algorithms for scientific computing in Python. Nature Methods, 17, 261–272.",
  "Jordahl, K., et al. (2020). GeoPandas: Python tools for geographic data [Software]. https://geopandas.org",
].sort();

const back = [
  new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun("References")] }),
  ...refs.map((r) => new Paragraph({ children: runs(r, { size: 20 }), indent: { left: 360, hanging: 360 }, spacing: { after: 80 } })),
  pageBreak(),
  H1("Team Member Contributions"),
  ...table("Contributions. Team: confirm these reflect actual work before submitting.",
    ["Member", "Contributions"],
    [
      ["Jonathan Musselwhite", "Data acquisition and GTFS/transit processing; network modeling (analyze_pharmacies.py: walk network, bus/rail transfer-capped graphs, multi-source labeling); path verification (verify_paths.py); repository and version-control coordination; dashboard development"],
      ["Olawumi O. Oladapo", "ACS 2024 race/ethnicity and income acquisition and cleaning; geography-granularity assessment (collect_data.py, choice of NSA unit); NSA→NPU aggregation; data-quality checks; dashboard development; visualization"],
      ["Amleset Abrhale", "Accessibility index construction (equal-weight and PCA); vulnerability profile; correlation and regression analysis; sensitivity analysis; clustering; scenario analysis; evaluation write-up; dashboard development"],
      ["All members", "Exploratory analysis, interpretation, dashboard review, report and presentation"],
    ], [1.7, 4.8], { leftAll: true }),
  pageBreak(),
  H1("Appendix"),
  P("Repository: https://github.com/FlippingBinary/DATA-404-01. Every statistic in this report is written to results/stats.json by src/build_index.py."),
  ...figure("fig04_map_stops_pharmacies.png", 5.4, "A1. Bus stops shaded by walking distance to the nearest pharmacy, with pharmacies overlaid."),
  ...figure("fig10_centroid_vs_multiorigin.png", 4.6, "A2. Centroid (single-point) versus multi-origin (all-intersection) index."),
  ...figure("fig14_within_nsa_range.png", 5.0, "A3. Best, average and worst intersection walking distance within the 15 lowest-access NSAs."),
  ...figure("fig11_cluster_selection.png", 4.0, "A4. Cluster selection: silhouette and bootstrap stability by k."),
  ...figure("fig13_regression_diagnostics.png", 5.2, "A5. Model 2 diagnostics: residuals versus fitted values and normal Q–Q plot."),
  ...table("A6. The ten lowest-access NSAs. \"In bottom 10\" = share of 1,000 random weightings that place the NSA in the lowest 10.",
    ["NSA", "Index", "Avg. walk (mi)", "Avg. bus (mi)", "Residents", "% Black", "Median income", "In bottom 10"],
    S.nsa_bottom10.map((d) => [d.nsa_name, f1(d.access_index), f2(d.walk_avg_mi), f2(d.bus_avg_mi), f0(d.tot_pop_2024), `${f0(d.pct_nh_black_2024)}%`, `$${f0(d.med_hh_income_2024)}`, `${f0(d.pct_draws_bottom10)}%`]),
    [0.85, 0.6, 0.8, 0.8, 0.8, 0.7, 0.95, 0.8]),
];

// ---------- document ----------
const doc = new Document({
  creator: "DATA 404 Team", title: "Pharmacy Access by Transit in Atlanta",
  styles: {
    default: { document: { run: { font: FONT, size: 22, color: INK } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 30, bold: true, color: HEAD }, paragraph: { spacing: { before: 300, after: 120 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 24, bold: true, color: HEAD }, paragraph: { spacing: { before: 200, after: 80 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [
    { reference: "bul", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 240 } } } }] },
    { reference: "num", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 300 } } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } }, titlePage: true },
    footers: {
      default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], size: 18, color: INK2 })] })] }),
      first: new Footer({ children: [] }),
    },
    children: [...title, ...abstract, ...intro, ...data, ...method, ...results, ...viz, ...discussion, ...conclusion, ...back],
  }],
});

Packer.toBuffer(doc).then((buf) => {
  const out = path.join(__dirname, "DATA404_Final_Report_Pharmacy_Transit_Access.docx");
  fs.writeFileSync(out, buf);
  console.log("wrote", out);
});
