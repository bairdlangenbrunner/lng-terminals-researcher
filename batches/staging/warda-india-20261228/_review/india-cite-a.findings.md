# Citation check: india-1 and india-2 updates and timeline files (110 records, 13 timeline entries)

Record numbers are positions in the updates file, counted from 0.

## High

1. india-2 [0],[3] Haldia FSRU Phase 1, FacilityType [ref] and Capacity [ref].
- Staged: new_value and ref_urls still contain https://therisk.global/energy/haldia-fsru-project/?srsltid=... although it is also in dropped_urls_dead and the note says "The dead therisk.global page is replaced."
- Page: page not found. The Internet Archive holds no copy.
- Change: remove the URL from both new values.

2. india-2 [14] Hazira, Owner [ref].
- Staged note: "The listed owner source is a dead link on the importers group's old site."
- Fact: the database Owner [ref] is https://giignl-documents.s3.fr-par.scw.cloud/public/ar-2023-annual-report.pdf. It opens, lists "Shell Energy India Private Ltd. (Shell 100%)" and stays in new_value.
- Change: rewrite the note; nothing is dead.

3. india-1 [9],[10] Crown Kakinada, gasworld link in dropped_urls_dead.
- Staged: "now returns page not found."
- Fact: https://www.gasworld.com/crown-lng-to-develop-lng-terminal-offshore-india/2021047.article returns a 403 bot check to curl. The browser-impersonating fetch is redirected to ".article.article/" and gets 404. An Internet Archive copy opens and names Crown LNG and Kakinada: http://web.archive.org/web/20220701043644/https://www.gasworld.com/crown-lng-to-develop-lng-terminal-offshore-india/2021047.article
- Change: keep the citation as the archive copy, or confirm in a real browser before dropping.

4. india-2 [31] Jafrabad FloatingVesselName; [44]-[46] Karaikal vessel fields; [43] Karaikal Operator.
- Staged: Phase 1 only.
- Database: Jafrabad Phase 2 also holds "Saros". Karaikal Phase 2 also holds FSU Ghasha, ADNOC and AG&P, and a blank Operator.
- Change: add the same edits to both Phase 2 rows.

## Medium

5. india-2 [13] Hazira, Capacity 5.20 to 6.28.
- ref_urls include GIIGNL 2025, which gives 5.2 (2.5 + 2.7), not 6.28.
- ET Infra of 12 Sep 2025 states 5 to 6.28. indiashippingnews ?p=72691 is a rewrite of it, so there is one origin. GIIGNL 2026 gives 5.2; IGU 2026 gives 5.00.
- Change: take GIIGNL 2025 out of the value's sources. Yellow is right. The reviewer could reasonably hold this one: the only support is one trade report of a clearance document.

6. india-2 [37]-[42] Karaikal, shelved.
- Status refs do not support shelving: the SANKALP 2025 report lists Karaikal (AG&P, 4) as "Proposed/Announced", and hydrocarbons-technology is a 2018 page giving completion in mid 2019.
- The note's "Against" section names only IGU. It should also name SANKALP 2025.
- The newest evidence, Reuters of 30 Jan 2024, is not in ref_urls. Archive copy: http://web.archive.org/web/20250321201646/https://www.reuters.com/markets/commodities/agp-lng-aims-start-developing-6-import-terminals-within-2-years-2024-01-30/ . It says AG&P aims to take a final investment decision within one to two years and names Karaikal. The inferred year 2026 is consistent with that.

7. india-2 [44]-[46] Karaikal vessel deletions.
- The only reason given is "GEM's carrier tracker" (scrapped, other owner). GEM is not allowed as a source, and no ref_url says scrapped or shows the vessel left the project. LNG Prime 69319 and Offshore Energy show the opposite, the 2020-22 plan.
- Change: find an independent scrapping source, or hold.

8. Not staged: Chhara CaptiveGasPower (database blank).
- https://www.hplng.in/overview.html lists "Gas Engine Generator (GEG)" under Utility Systems. The page is already used in india-1 [4].
- Change: consider True. The page does not say the fuel outright or confirm operation.

9. india-1 [27] Dhamra Status [ref].
- outlookbusiness is dated 17 Apr 2023 and repeats the TotalEnergies release ("expected to start commercial operations at end of May 2023"). The note calls it a report on the start of operations. Neither shows operations had started, and the two are one origin.
- Change: add https://dltpl.adani-total.in/about-us, which records commissioning and send-out, and fix the note.

10. Confidence too high (one source each, or one that states the value).
- india-2 [15], [50], [56] Operator for Hazira, Kochi, Mundra: GIIGNL 2026 only, marked green. Should be yellow.
- india-1 [6] Chhara ProposalYear 2013, green: only LNG Prime states 2013. BusinessLine does not give it and Projects Today starts at 2014. Add ICRA (https://www.icra.in/Rating/ShowRationalReportFilePdfViewer/142232, "Incorporated in October 2013") and green holds.

## Low

- india-1 [0] AMNS Status [ref]: the maritimegateway article (May 2023) is about the planned port and LNG capacity, not the cancellation. The cancellation itself rests on the Petrowatch headline, correctly yellow.
- india-1 [16] Dabhol planned start: the existing nasdaq URL ends ",:0" (malformed, could not be reached). psuwatch reports a June 2025 breakwater and does not support 2022.
- india-1 [30] Dhamra planned start and [44]-[45] Gopalpur: some refs support a different value or the old floating plan (Offshore Energy Feb 2021; lngprime 66194).
- india-1 [41] Ennore CaptiveGasPower: could add Black & Veatch (https://www.bv.com/projects/ennore-lng-terminal-black-veatch-completes-design-commissioning-lng-regasification/), "27-megawatt captive combined heat and power plant". Rolls-Royce says 28 MW.
- india-2 [7]-[12] Haldia cost: PIB states about Rs 260 crore. The same figure goes on both phases, so it would double if summed. PIB names East Horizon Pvt Limited as licensee; the owners in the database are Invenire and Excelerate, and no note explains the link.
- india-2 [32]-[36] Jaigarh: henergy.com says "shall commission ... in March 2022", so it is an old page. The Economic Times page shows "Last Updated: Sep 13, 2024" against the note's 12 Sept. The igu.org 2024 page (404) stays in [36] twice; an archive copy exists (20250116103105).
- Formatting: several new_value and ref_urls entries have trailing commas, ",,", duplicated URLs or space separators (india-2 [0]-[6], [14], [19], [26], [31], [36], [37], [62], [63]).

## Checked and found right
- Jaigarh owner: Western Concessions is named as the H-Energy company holding the terminal (henergy.com, ET). A web search found talks only, no completed AG&P purchase. Yellow is right.
- AMNS: Petrowatch headline and date; Argus location.
- Jafrabad: Swan 63%, IFFCO related party to 20 Aug 2024, Rs 4,500 crore / over 3,500 crore, FSRU sale, GIIGNL p43. The 15/11/11 shares are openly noted as unverified database values.
- Dahej: capacity 15 to 17.5, ADB loan, gas turbines installed (not operating April 2025 to March 2026).
- Dhamra: 29 MW (three 9.6 MW gas gensets), cost, ground breaking, dropped Cyprus links are a different project.
- Ennore cost and owner split source; Kochi cost, 2007 construction, captive plant; Mundra cost and 70:30; Chhara financing, sole ownership (March 2021), planned 2022; Hope Town developer, 0.07 mtpa, 2022; power station supply; Gopalpur land-based; Haldia Rs 260 crore and 2025 licence award; Crown subsidiary; Dabhol Enron dates and breakwater; GIIGNL p56-57 operator rows.
- Timeline entries match their update records and sources; no separate errors beyond those above.

## Not checked or not readable
- S&P Global (403): Haldia 300 million US dollars and owner, Karaikal interview.
- Times of India (403): three links, including the old Jafrabad ownership.
- ngsindia (firewall page only), so the claim about what the old Jaigarh owner source says is unverified.
- indiaseatradenews and nasdaq (no response), hindustanpetroleum (empty), iocl (redirect), Reuters Shell 2017 (401).
- Google Maps coordinates.
- Records not named above that only add a reference were checked less closely than value changes.
