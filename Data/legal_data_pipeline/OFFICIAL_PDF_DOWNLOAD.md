# Official Central Legal PDFs

The scripts in `Data/legal_data_pipeline/` download Central Acts, Rules, and
Regulations from the official India Code catalogue. Run them from the project
root:

```powershell
python .\Data\legal_data_pipeline\download_official_central_acts.py
python .\Data\legal_data_pipeline\rename_official_central_acts.py
python .\Data\legal_data_pipeline\download_official_central_rules.py
python .\Data\legal_data_pipeline\download_official_central_regulations.py
```

PDFs and per-collection manifests belong in the sibling folders
`Data/official_central_acts_pdfs/`, `Data/official_rules_pdfs/`, and
`Data/official_regulations_pdfs/`, where the ingestion pipeline reads them.
The downloader manifests retain India Code item/content URLs and checksum
results. A checksum mismatch or an existing file without a verified checksum
is reported as a failed download run and needs review before treating the
collection as integrity-verified. On a Central Acts rerun, checksum-mismatched
existing files are fetched again and replaced only if the fresh bytes match the
catalogue checksum. Rules and Regulations use the same verify-before-replace
behavior when a checksum is available.

The Central Acts downloader resumes on rerun and records results for catalogue
entries that lack an English PDF as well. Catalogue counts can change over time.
