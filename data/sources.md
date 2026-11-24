# Data sources

All figures come from the annual **"Crime Review – Tamil Nadu" (Statistics volume)**,
published by the **State Crime Records Bureau (SCRB), Tamil Nadu Police**, on the pattern of
NCRB's "Crime in India". Copies were downloaded from **OpenCity** (data.opencity.in).

| Year | Local file | SHA-256 | Download URL |
|---|---|---|---|
| 2019 | `data/raw/crime_review_2019.pdf` | `19332BA560BC74B23109EC830CABC6DB197E8200BC0A4D82613506F7F9ACB599` | https://data.opencity.in/dataset/1ae54d8f-6cbd-4cda-9021-d46314f2b17c/resource/c6759bab-4596-4c1d-8f33-bc0d2396b245/download/2ac03f2a-fdc7-43c4-8fbf-47b963e34804.pdf |
| 2020 | `data/raw/crime_review_2020.pdf` | `0F7CBD34479F4A026D796F14BD0999D38A05999882F3A2F4F5F0A0DD2412459A` | https://data.opencity.in/dataset/1ae54d8f-6cbd-4cda-9021-d46314f2b17c/resource/d241b89f-5cae-4df8-a342-c6e25e537819/download/8a8bade6-ce22-4a62-ab77-02a57b287b3d.pdf |
| 2021 | `data/raw/crime_review_2021.pdf` | `839860FDEC12DD1140596AB897DBA16B2F30113CD978D7579FAACDF9F3A0EC7E` | https://data.opencity.in/dataset/1ae54d8f-6cbd-4cda-9021-d46314f2b17c/resource/ebdff980-5111-4205-b900-27904a1c3e48/download/bc01883a-c56f-433e-ba09-19b7b57f940b.pdf |
| 2022 | `data/raw/crime_review_2022.pdf` | `F0A287FE0C20AD7CA50D76408479B70FF73155F027F724E8144262B4077A50C0` | https://data.opencity.in/dataset/76c33aa2-761f-43fc-859d-013dc4ee3269/resource/9a48d07d-a233-4b85-946e-95eb3741702b/download/474d4eed-f4f8-47bb-aab9-a85771cb478a.pdf |
| 2023 | `data/raw/crime_review_2023.pdf` | `A094D7A0C1625B0FB827E48C027F4EA0D29832226F18D5B5DBCB1CAC36F253DB` | https://data.opencity.in/dataset/178dac25-3381-4fd3-8793-66b77ffd549a/resource/af64a5fb-296c-4729-b591-846757d2be8a/download/tn_cr_statistics_2023.pdf |

Verify your copies (PowerShell):

    Get-FileHash data\raw\*.pdf -Algorithm SHA256

## Tables used

- **Table 1.7**: IPC Crimes (Crime Head-wise & District-wise): incidence (I), victims (V),
  rate per lakh population (R), for every police unit and crime head.
- **Tables 1.4 / 1.5**: total IPC and SLL crimes per unit, projected population.

## Attribution

Source: State Crime Records Bureau, Tamil Nadu, "Crime Review – Tamil Nadu" 2019–2023,
via OpenCity (data.opencity.in). This repository republishes derived, aggregated figures
for analysis and education.

## Caveats

- Figures are **registered cases**, not the true level of crime: many crimes are never reported.
- Data is as reported by the police; this project does not verify it.
- Police units change over time (e.g. Avadi and Tambaram commissionerates, and new districts
  such as Chengalpattu, Kallakurichi, Mayiladuthurai, Ranipet, Tenkasi, Tiruppattur),
  so year-on-year comparisons for affected areas need care.
- 2020–2021 figures include large numbers of COVID-period cases, so compare those years
  with caution.