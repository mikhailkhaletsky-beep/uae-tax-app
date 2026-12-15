"""Master metadata for the acts in the database (pilot: Corporate Tax Law + Cabinet Decisions).

Maintenance notes
  * `editions` lists every edition we hold the English text of. Exactly one has current=True.
  * `src` is a key in sources/urls.json (pdf file sources/pdf/<key>.pdf) or a manual text (sources/manual/<key>.txt).
  * Dates are ISO (YYYY-MM-DD). Dates were taken from the document text (headers / signature blocks),
    not from the portals' "issue date" columns, which are unreliable.
"""
import re

# Sidebar / "Related acts" sections.  Acts of group "fta" also carry `sub` (one of FTA_SUBS).
GROUPS = [
    ("law", "Corporate Tax Law"),
    ("cabinet", "Cabinet Decisions"),
    ("ministerial", "Ministerial Decisions"),
    ("fta", "Federal Tax Authority"),
    ("related", "Related: Tax Procedures"),
]
FTA_SUBS = [
    ("decision", "FTA Decisions"),
    ("guide", "FTA Guides"),
    ("clarification", "FTA Public Clarifications"),
    ("bulletin", "FTA Tax Bulletin"),
    ("private", "FTA Private Clarifications"),
]

# Filter types of the search page (the FTA group is split by document type).
TYPES = [
    ("law", "Corporate Tax Law"),
    ("cabinet", "Cabinet Decisions"),
    ("ministerial", "Ministerial Decisions"),
    ("fta-decision", "FTA Decisions"),
    ("fta-guide", "FTA Guides"),
    ("fta-clarification", "FTA Public Clarifications"),
    ("fta-bulletin", "FTA Tax Bulletin"),
    ("fta-private", "FTA Private Clarifications"),
    ("related", "Related: Tax Procedures"),
]


def type_of(a):
    return "fta-" + a["sub"] if a["group"] == "fta" else a["group"]


def type_label(a):
    return dict(TYPES)[type_of(a)]


TOPICS = [
    "Core law",
    "Rates and thresholds",
    "Tax residency and nexus",
    "Exempt persons",
    "Free zones",
    "Investment funds and partnerships",
    "Natural persons",
    "Penalties and procedures",
    "Top-up Tax (Pillar Two)",
    "Tax credits and incentives",
    "Taxable income and deductions",
    "Reliefs, groups and restructuring",
    "Accounting, audit and records",
]


# Editorial terminology rules for the text of Federal Decree-Law No. 47 of 2022 (applied when a text is loaded; the source
# files stay untouched).  Each rule is (regex, replacement); the first group of rules unifies wording, the second makes
# every use of a defined term of Article 1 match its definition.  Rules are listed on the "About" page.
DEFINED_TERMS = [
    "Withholding Tax Credit", "Withholding Tax", "Corporate Tax Payable", "Corporate Tax", "Foreign Tax Credit",
    "Non-Resident Person", "Resident Person", "Permanent Establishment", "Qualifying Mutual Fund",
    "Administrative Fines", "Multinational Enterprise",
]
NORMALIZE_LAW = [
    (r"(?i)\bsupplementary tax\b", "Top-up Tax"),
    (r"(?i)\btop-up tax\b", "Top-up Tax"),
    (r"\bDecree by Law\b", "Decree-Law"),
    (r"\bAdministrative Penalties\b", "Administrative Fines"),
    (r"\bresolution to be resolution issued\b", "decision to be issued"),      # slip in the source of Article 3(1)
    (r"\bresolution to be issued\b", "decision to be issued"),
    (r"\bCabinet Decision\b", "Cabinet decision"),
    (r"\b(R|r)esolutions\b", lambda m: ("D" if m.group(1) == "R" else "d") + "ecisions"),
    (r"\b(R|r)esolution\b", lambda m: ("D" if m.group(1) == "R" else "d") + "ecision"),
] + [
    (r"(?i)\b" + re.escape(t).replace(r"\ ", r"[ ]").replace(r"\-", "-") + r"(s?)\b", (lambda t: lambda m: t + m.group(1))(t))
    for t in DEFINED_TERMS
]

FDL47 = "Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses"

ACTS = [
    # ------------------------------------------------------------------ LAW
    dict(
        id="L-01", slug="fdl-47-2022", group="law", normalize=NORMALIZE_LAW, short="Federal Decree-Law No. 47 of 2022",
        subject="Taxation of Corporations and Businesses",
        title=FDL47, topics=["Core law"],
        status="in_force", status_label="In force (as amended)",
        issued="2022-10-03", effective="15 days after publication in the Official Gazette",
        sources=[dict(id="orig2022", src="L-01_EN-2022-MOF", label="Original text of 2022 as published by the Ministry of Finance (source of earlier wording)")],
        editions=[
            dict(id="2025-10", label="Consolidated text as amended by Federal Decree-Laws No. 60 of 2023, No. 40 of 2024 and No. 28 of 2025",
                 short="As amended by FDL 60/2023, 40/2024 and 28/2025", date="2025-10-15",
                 applies="15 October 2025", src="L-01_EN-UAELEG", manual=True, current=True, publisher="UAE Legislation portal",
                 source_url="https://uaelegislation.gov.ae/en/legislations/1582", source_name="UAE Legislation portal (uaelegislation.gov.ae)",
                 ar="L-01_AR-MOF", ar_publisher="Ministry of Finance (consolidated Arabic text, 13 January 2026)",
                 amended_by=["L-02", "L-03", "L-04"], law="L-04"),
            dict(id="2024-10", label="Text as amended by Federal Decree-Laws No. 60 of 2023 and No. 40 of 2024 (before Federal Decree-Law No. 28 of 2025)",
                 short="As amended by FDL 60/2023 and 40/2024", date="2024-10-01",
                 applies="1 June 2023 (Articles 45 and 46, FDL 40/2024); 1 November 2023 (FDL 60/2023)",
                 until="15 October 2025 by FDL 28/2025", publisher="UAE Legislation portal",
                 derive=dict(base="2025-10", ops=[("replace", "44"), ("remove", "49 bis")]),
                 amended_by=["L-02", "L-03"], law="L-03"),
            dict(id="2023-11", label="Text as amended by Federal Decree-Law No. 60 of 2023 (before Federal Decree-Law No. 40 of 2024)",
                 short="As amended by FDL 60/2023", date="2023-11-01",
                 applies="1 November 2023", until="1 October 2024 by FDL 40/2024 (Articles 45 and 46 as replaced apply retroactively from 1 June 2023)",
                 publisher="UAE Legislation portal",
                 derive=dict(base="2024-10", ops=[("replace", "45"), ("replace", "46")]),
                 amended_by=["L-02"], law="L-02"),
            dict(id="2022-10", label="Original text of 2022 (before any amendment)",
                 short="Original text (2022)", date="2022-10-25",
                 applies="25 October 2022 (15 days after publication in the Official Gazette on 10 October 2022)", until="1 November 2023 by FDL 60/2023",
                 publisher="UAE Legislation portal",
                 derive=dict(base="2023-11", ops=[("defs_remove", "1", ["Top-up Tax", "Multinational Enterprise"]),
                                                   ("clause_remove", "3", "3."), ("replace", "65")]),
                 amended_by=[], law=None),
        ],
        history=[
            dict(date="2022-10-25", text="Law in force (15 days after publication in the Official Gazette on 10 October 2022)", ref=None),
            dict(date="2023-06-01", text="Federal Decree-Law No. 40 of 2024 (issued 1 Oct 2024) replaces Articles 45 and 46 with effect from this date", ref="L-03"),
            dict(date="2023-11-01", text="Federal Decree-Law No. 60 of 2023 (issued 2 Oct 2023) in force: Top-up Tax definitions, Article 3 clause 3, Article 65 replaced", ref="L-02"),
            dict(date="2025-10-15", text="Federal Decree-Law No. 28 of 2025 (issued 1 Oct 2025) in force: Article 44 replaced, Article 49 bis added", ref="L-04"),
        ],
    ),
    dict(
        id="L-02", slug="fdl-60-2023", group="law", nav=False, short="Federal Decree-Law No. 60 of 2023",
        subject="Amending FDL 47/2022 (Top-up Tax)",
        title="Federal Decree-Law No. 60 of 2023 Amending Certain Provisions of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Core law", "Top-up Tax (Pillar Two)"],
        status="in_force", status_label="In force",
        issued="2023-10-02", effective="2023-11-01",
        editions=[dict(id="mof-2023", label="Text as published by the Ministry of Finance", short="MOF text", date="2023-10-02",
                       src="L-02_EN-MOF", ar="L-02_AR-MOF", current=True, publisher="Ministry of Finance")],
        amends=["L-01"],
    ),
    dict(
        id="L-03", slug="fdl-40-2024", group="law", nav=False, short="Federal Decree-Law No. 40 of 2024",
        subject="Amending FDL 47/2022 (Articles 45, 46 – Withholding Tax)",
        title="Federal Decree-Law No. 40 of 2024 Amending Certain Provisions of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Core law"],
        status="in_force", status_label="In force",
        issued="2024-10-01", effective="2023-06-01",
        editions=[dict(id="machine", label="Machine translation of the Arabic original (no official English text found)", short="Machine translation",
                       date="2024-10-01", src="L-03_EN", manual=True, machine=True, ar="L-03_AR-MOJ",
                       ar_publisher="Ministry of Justice (moj.gov.ae)", current=True, publisher="Machine translation")],
        amends=["L-01"], this_target="L-01",
    ),
    dict(
        id="L-04", slug="fdl-28-2025", group="law", nav=False, short="Federal Decree-Law No. 28 of 2025",
        subject="Amending FDL 47/2022 (Articles 44, 49 bis)",
        title="Federal Decree-Law No. 28 of 2025 Amending Certain Provisions of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Core law", "Tax credits and incentives"],
        status="in_force", status_label="In force",
        issued="2025-10-01", effective="2025-10-15",
        editions=[dict(id="machine", label="Machine translation of the Arabic original (no official English text found)", short="Machine translation",
                       date="2025-10-01", src="L-04_EN", manual=True, machine=True, ar="L-04_AR-USER",
                       ar_phrase="shown below as supplied by the database owner", current=True, publisher="Machine translation")],
        amends=["L-01"], this_target="L-01",
    ),
    # ------------------------------------------------------------------ CABINET DECISIONS
    dict(
        id="CD-01", slug="cd-116-2022", group="cabinet", short="Cabinet Decision No. 116 of 2022",
        subject="Annual income subject to Corporate Tax",
        title="Cabinet Decision No. 116 of 2022 on the Determination of Annual Income Subject to Corporate Tax",
        topics=["Rates and thresholds"], status="in_force", status_label="In force",
        issued="2022-12-30", effective="2023-02-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2022-12-30",
                       src="CD-01_EN-MOF", ar="CD-01_AR-MOF", current=True, publisher="Ministry of Finance")],
    ),
    dict(
        id="CD-02", slug="cd-85-2022", group="cabinet", short="Cabinet Decision No. 85 of 2022",
        subject="Tax residency",
        title="Cabinet Decision No. 85 of 2022 on Determination of Tax Residency",
        topics=["Tax residency and nexus"], status="in_force", status_label="In force",
        issued="2022-09-02", effective="2023-03-01",
        editions=[dict(id="fta", label="Text as published by the Federal Tax Authority", short="FTA text", date="2022-09-02",
                       src="CD-02_EN-FTA", ar="CD-02_AR-FTA", current=True, publisher="Federal Tax Authority")],
    ),
    dict(
        id="CD-03", slug="cd-37-2023", group="cabinet", short="Cabinet Decision No. 37 of 2023",
        subject="Qualifying Public Benefit Entities",
        title="Cabinet Decision No. 37 of 2023 Regarding the Qualifying Public Benefit Entities for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Exempt persons"], status="in_force", status_label="In force (as amended)",
        issued="2023-04-07", effective="2023-04-15",
        editions=[
            dict(id="mof-2026-09", label="Consolidated text with the list of entities, Ministry of Finance, updated September 2026",
                 short="MOF consolidated, Sep 2026", date="2026-09-30", src="CD-03_EN-MOF", ar="CD-03_AR-MOF", current=True, publisher="Ministry of Finance"),
            dict(id="fta-2026-02", label="Consolidated text with the list of entities, Federal Tax Authority, re-posted Feb 2026",
                 short="FTA consolidated, Feb 2026", date="2026-02-28", src="CD-03_EN-FTA", crop="-x 0 -y 0 -W 430 -H 842", tables_only=True,
                 note="Only the lists of entities are reproduced for this archived edition. The article text is not shown because the source is a two-column Arabic/English layout that cannot be extracted reliably; read the current edition or the Arabic original.",
                 ar="CD-03_AR-FTA", publisher="Federal Tax Authority"),
        ],
        history=[dict(date="2023-04-15", text="Cabinet Decision No. 37 of 2023 takes effect; the list of entities has since been amended by many Cabinet Decisions (for example Nos. 34, 70, 77, 78, 113, 128-130 of 2024 and Nos. 32, 33, 46-51, 70, 90, 95, 96, 115, 133 of 2025)", ref=None)],
    ),
    dict(
        id="CD-04", slug="cd-49-2023", group="cabinet", short="Cabinet Decision No. 49 of 2023",
        subject="Natural persons subject to Corporate Tax",
        title="Cabinet Decision No. 49 of 2023 on Specifying the Categories of Businesses or Business Activities Conducted by a Resident or Non-Resident Natural Person that are Subject to Corporate Tax",
        topics=["Natural persons"], status="in_force", status_label="In force",
        issued="2023-05-08", effective="2023-06-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2023-05-08",
                       src="CD-04_EN-MOF", ar="CD-04_AR-MOF", current=True, publisher="Ministry of Finance")],
    ),
    dict(
        id="CD-05", slug="cd-55-2023", group="cabinet", short="Cabinet Decision No. 55 of 2023",
        subject="Qualifying Income of Free Zone Persons (repealed)",
        title="Cabinet Decision No. 55 of 2023 on Determining Qualifying Income for the Qualifying Free Zone Person for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Free zones"], status="repealed", status_label="Repealed",
        issued="2023-05-30", effective="2023-06-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2023-05-30",
                       src="CD-05_EN-MOF", ar="CD-05_AR-MOF", current=True, publisher="Ministry of Finance")],
        repealed_by="CD-09",
        status_note="Repealed by Article 10 of Cabinet Decision No. 100 of 2023.",
    ),
    dict(
        id="CD-06", slug="cd-56-2023", group="cabinet", short="Cabinet Decision No. 56 of 2023",
        subject="Non-resident person's nexus (repealed)",
        title="Cabinet Decision No. 56 of 2023 on Determination of a Non-Resident Person's Nexus in the State for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Tax residency and nexus"], status="repealed", status_label="Repealed (applies to periods before 2025)",
        issued="2023-05-30", effective="2023-06-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2023-05-30",
                       src="CD-06_EN-MOF", ar="CD-06_AR-MOF", current=True, publisher="Ministry of Finance")],
        repealed_by="CD-13",
        status_note="Repealed by Article 6 of Cabinet Decision No. 35 of 2025, but it continues to apply to Tax Periods that commenced before 1 January 2025.",
    ),
    dict(
        id="CD-07", slug="cd-75-2023", group="cabinet", short="Cabinet Decision No. 75 of 2023",
        subject="Administrative penalties",
        title="Cabinet Decision No. 75 of 2023 and its amendments on the Administrative Penalties for Violations Related to the Application of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Penalties and procedures"], status="in_force", status_label="In force (as amended)",
        issued="2023-07-10", effective="2023-08-01",
        editions=[dict(id="mof-2024", label="Consolidated text including Cabinet Decision No. 10 of 2024, Ministry of Finance", short="MOF consolidated, with CD 10/2024",
                       date="2024-03-01", src="CD-07_EN-MOF", ar="CD-07_AR-MOF", current=True, publisher="Ministry of Finance")],
        history=[dict(date="2024-03-01", text="Amended by Cabinet Decision No. 10 of 2024 (issued 22 Feb 2024): violation No. 14 added to the schedule", ref="CD-10")],
    ),
    dict(
        id="CD-08", slug="cd-81-2023", group="cabinet", short="Cabinet Decision No. 81 of 2023",
        subject="Qualifying Investment Funds (repealed)",
        title="Cabinet Decision No. 81 of 2023 on Conditions for Qualifying Investment Funds for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Investment funds and partnerships"], status="repealed", status_label="Repealed (applies to periods before 2025)",
        issued="2023-07-18", effective="Day after publication in the Official Gazette",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2023-07-18",
                       src="CD-08_EN-MOF", ar="CD-08_AR-FTA", ar_publisher="Federal Tax Authority (tax.gov.ae)", current=True, publisher="Ministry of Finance")],
        repealed_by="CD-12",
        status_note="Repealed by Article 8 of Cabinet Decision No. 34 of 2025, but it continues to apply to Tax Periods that commenced before 1 January 2025.",
    ),
    dict(
        id="CD-09", slug="cd-100-2023", group="cabinet", short="Cabinet Decision No. 100 of 2023",
        subject="Qualifying Income of Free Zone Persons",
        title="Cabinet Decision No. 100 of 2023 on Determining Qualifying Income for the Qualifying Free Zone Person for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Free zones"], status="in_force", status_label="In force",
        issued="2023-10-25", effective="2023-06-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2023-10-25",
                       src="CD-09_EN-MOF", ar="CD-09_AR-MOF", current=True, publisher="Ministry of Finance")],
        repeals=["CD-05"],
    ),
    dict(
        id="CD-10", slug="cd-10-2024", group="cabinet", short="Cabinet Decision No. 10 of 2024",
        subject="Amending the penalties schedule",
        title="Cabinet Decision No. 10 of 2024 Amending Certain Provisions of Cabinet Decision No. 75 of 2023 on the Administrative Penalties for Violations Related to the Application of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Penalties and procedures"], status="in_force", status_label="In force",
        issued="2024-02-22", effective="2024-03-01",
        editions=[dict(id="machine", label="Machine translation of the Arabic original (no official English text found)", short="Machine translation",
                       date="2024-02-22", src="CD-10_EN", manual=True, machine=True, ar="CD-10_AR-MOF", current=True, publisher="Machine translation")],
        amends=["CD-07"],
    ),
    dict(
        id="CD-11", slug="cd-142-2024", group="cabinet", short="Cabinet Decision No. 142 of 2024",
        subject="Top-up Tax on Multinational Enterprises",
        title="Cabinet Decision No. 142 of 2024 on the Imposition of Top-up Tax on Multinational Enterprises",
        topics=["Top-up Tax (Pillar Two)"], status="in_force", status_label="In force",
        issued="2024-12-31", effective="2025-01-01",
        editions=[dict(id="fta-gazette", label="Text as published in the Official Gazette (English version posted by the Federal Tax Authority)", short="FTA text (Official Gazette version)",
                       date="2024-12-31", src="CD-11_EN-FTA", ar="CD-11_AR-FTA", current=True, publisher="Federal Tax Authority")],
    ),
    dict(
        id="CD-12", slug="cd-34-2025", group="cabinet", short="Cabinet Decision No. 34 of 2025",
        subject="Qualifying Investment Funds and Limited Partnerships",
        title="Cabinet Decision No. 34 of 2025 on Qualifying Investment Funds and Qualifying Limited Partnerships for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Investment funds and partnerships"], status="in_force", status_label="In force",
        issued="2025-03-27", effective="2025-03-27",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2025-03-27",
                       src="CD-12_EN-MOF", ar="CD-12_AR-MOF", current=True, publisher="Ministry of Finance")],
        repeals=["CD-08"],
    ),
    dict(
        id="CD-13", slug="cd-35-2025", group="cabinet", short="Cabinet Decision No. 35 of 2025",
        subject="Non-resident person's nexus",
        title="Cabinet Decision No. 35 of 2025 on Determination of a Non-Resident Person's Nexus in the State for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Tax residency and nexus"], status="in_force", status_label="In force",
        issued="2025-03-27", effective="2025-03-27",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2025-03-27",
                       src="CD-13_EN-MOF", ar="CD-13_AR-MOF", current=True, publisher="Ministry of Finance")],
        repeals=["CD-06"],
    ),
    dict(
        id="CD-14", slug="cd-55-2025", group="cabinet", short="Cabinet Decision No. 55 of 2025",
        subject="Exempting certain persons",
        title="Cabinet Decision No. 55 of 2025 on Exempting Certain Persons from Corporate Tax for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Exempt persons"], status="in_force", status_label="In force",
        issued="2025-05-02", effective="2023-06-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2025-05-02",
                       src="CD-14_EN-MOF", ar="CD-14_AR-MOF", current=True, publisher="Ministry of Finance")],
    ),
    dict(
        id="CD-15", slug="cd-63-2025", group="cabinet", short="Cabinet Decision No. 63 of 2025",
        subject="Unincorporated partnerships",
        title="Cabinet Decision No. 63 of 2025 on an Unincorporated Partnership That Is Treated as a Taxable Person in Its Own Right for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Investment funds and partnerships"], status="in_force", status_label="In force",
        issued="2025-05-14", effective="2023-06-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2025-05-14",
                       src="CD-15_EN-MOF", ar="CD-15_AR-MOF", current=True, publisher="Ministry of Finance")],
    ),
    dict(
        id="CD-16", slug="cd-215-2025", group="cabinet", short="Cabinet Decision No. 215 of 2025",
        subject="Research and Development tax credit",
        title="Cabinet Decision No. 215 of 2025 on R&D Tax Credit for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Tax credits and incentives"], status="in_force", status_label="In force",
        issued="2025-12-31", effective="Day after publication in the Official Gazette; applies to Tax Periods starting on or after 1 Jan 2026",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2025-12-31",
                       src="CD-16_EN-MOF", ar="CD-16_AR-MOF", current=True, publisher="Ministry of Finance")],
    ),
    dict(
        id="CD-17", slug="cd-1-2026", group="cabinet", short="Cabinet Decision No. 1 of 2026",
        subject="Exempting certain sports entities",
        title="Cabinet Decision No. 1 of 2026 on Exempting Certain Sports Entities from Corporate Tax for the Purposes of Federal Decree-Law No. 47 of 2022 on the Taxation of Corporations and Businesses",
        topics=["Exempt persons"], status="in_force", status_label="In force",
        issued="2026-01-12", effective="2023-06-01",
        editions=[dict(id="mof", label="Text as published by the Ministry of Finance", short="MOF text", date="2026-01-12",
                       src="CD-17_EN-MOF", ar="CD-17_AR-MOF", current=True, publisher="Ministry of Finance")],
    ),
    # ------------------------------------------------------------------ RELATED: TAX PROCEDURES
    dict(
        id="R-01", slug="cd-74-2023", group="related", short="Cabinet Decision No. 74 of 2023",
        subject="Executive Regulation of the Tax Procedures Law",
        title="Cabinet Decision No. 74 of 2023 on the Executive Regulation of Federal Decree-Law No. 28 of 2022 on Tax Procedures",
        topics=["Penalties and procedures"], status="in_force", status_label="In force (as amended)",
        issued="2023-07-10", effective="2023-08-01",
        editions=[dict(id="mof-2026-04", label="Consolidated text including Cabinet Decision No. 17 of 2026, Ministry of Finance", short="MOF consolidated, 1 Apr 2026",
                       date="2026-04-01", src="R-01_EN-MOF", ar="R-01_AR-MOF", current=True, publisher="Ministry of Finance")],
        history=[dict(date="2026-04-01", text="Amended by Cabinet Decision No. 17 of 2026 (issued 23 Mar 2026)", ref=None)],
    ),
    dict(
        id="R-02", slug="fdl-28-2022", group="related", short="Federal Decree-Law No. 28 of 2022",
        subject="Tax Procedures",
        title="Federal Decree-Law No. 28 of 2022 on Tax Procedures",
        topics=["Penalties and procedures"], status="in_force", status_label="In force (as amended)",
        issued="2022-09-30", effective="2023-03-01",
        editions=[
            dict(id="mof-2026-12", label="Consolidated text including Federal Decree-Laws No. 17 of 2024, No. 17 of 2025 and No. 15 of 2026, Ministry of Finance",
                 short="MOF consolidated, Dec 2026", date="2026-12-11", src="R-02_EN-MOF-2026-12", current=True, publisher="Ministry of Finance",
                 note="This edition reflects Federal Decree-Law No. 15 of 2026 (issued 2 Oct 2026). The Ministry of Finance announcement of 11 Dec 2026 says the amendments take effect on 15 Nov 2026; the title page of the consolidated text says 10 Nov 2026. The Arabic consolidated text for this edition has not been loaded yet; the Arabic text prevails."),
            dict(id="mof-2026", label="Consolidated text including Federal Decree-Laws No. 17 of 2024 and No. 17 of 2025, Ministry of Finance",
                 short="MOF consolidated, 29 Nov 2025", date="2025-11-29", src="R-02_EN-MOF", ar="R-02_AR-UAELEG", ar_publisher="UAE Legislation portal (uaelegislation.gov.ae), consolidated text of January 2026", current=False, publisher="Ministry of Finance"),
        ],
        history=[
            dict(date="2024-10-30", text="Amended by Federal Decree-Law No. 17 of 2024 (issued 30 Sep 2024)", ref=None),
            dict(date="2026-01-01", text="Amended by Federal Decree-Law No. 17 of 2025 (issued 1 Oct 2025)", ref=None),
            dict(date="2026-11-15", text="Amended by Federal Decree-Law No. 15 of 2026 (issued 2 Oct 2026); effective 15 Nov 2026 according to the Ministry of Finance announcement of 11 Dec 2026 (the title page of the consolidated text says 10 Nov 2026)", ref=None),
        ],
    ),
]

# Watch list: not part of the pilot, tracked for weekly monitoring only
WATCH = [
    dict(id="R-03", short="Cabinet Decision No. 209 of 2025", title="Cabinet Decision on Exchange of Information Upon Request for Tax Purposes",
         note="Seen only on uaelegislation.gov.ae. Not loaded."),
    dict(id="R-04", short="Expected Cabinet Decision under Article 49 bis", title="Cabinet Decision on conditions, timeframes and procedures for claiming payment of unutilised tax credits",
         note="Required by Article 49 bis of Federal Decree-Law No. 47 of 2022. Not yet published as of 26 Oct 2026. Not loaded."),
]


# Short descriptive names shown in the sidebar (the full title stays on the act's own page).
NAMES = {
    "L-01": "Corporate Tax Law",
    "CD-01": "Rate bands: 0% up to AED 375,000",
    "CD-02": "Tax residency",
    "CD-03": "Qualifying Public Benefit Entities",
    "CD-04": "Natural persons: business income over AED 1m",
    "CD-05": "Free Zone Qualifying Income",
    "CD-06": "Non-Resident Person's nexus",
    "CD-07": "Administrative penalties",
    "CD-08": "Qualifying Investment Funds",
    "CD-09": "Free Zone Persons: Qualifying Activities and Income",
    "CD-10": "Penalty schedule amended",
    "CD-11": "Top-up Tax on multinationals (Pillar Two)",
    "CD-12": "Investment Funds and Limited Partnerships",
    "CD-13": "Non-Resident Person's nexus",
    "CD-14": "Foreign entities wholly owned by Exempt Persons",
    "CD-15": "Unincorporated partnerships as Taxable Persons",
    "CD-16": "R&D tax credit",
    "CD-17": "Sports entities exemption",
}
import acts_mof as _mof
import acts_fta as _fta

ACTS.extend(_mof.build())
ACTS.extend(_fta.build())
for _a in ACTS:
    _a.setdefault("name", NAMES.get(_a["id"], _a["subject"]))
