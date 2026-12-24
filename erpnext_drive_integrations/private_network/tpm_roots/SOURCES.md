# TPM makers' certificates (P366, conditions b and e)

The root and intermediate certificates of the TPM makers whose endorsement-key (EK) certificates the ERP checks
(`../tpm_makers.py`): AMD (fTPM and Pluton), Intel (PTT), Infineon, Nuvoton and STMicroelectronics. Public CA
certificates, published by the makers; nothing secret. Each file's SHA-256 is in `SHA256SUMS`, checked by
`tests/test_thinclient_tpm_makers.py`.

| Files | Source | Checked |
|---|---|---|
| `AMD/`, `Intel/`, `Infineon/`, `Nuvoton/`, `STMicro/` (`RootCA/`, `IntermediateCA/`), except the two below | Microsoft's bundle of the TPM makers' certificates, `TrustedTpm.cab`, from `https://go.microsoft.com/fwlink/?linkid=2097925` (served by download.microsoft.com over https), dated 17 November 2026 in the cabinet, SHA-256 `df1693d826ba89967f3cbf96d6b3fdcf6ff25c2f802032355b636bb93fa4a96b`; downloaded 24 December 2026. The bundle's folders for these five makers, as they are (its `readme.txt` left out). | all 336 read by `tpm_makers.parse`; every intermediate but 36 of AMD's chains to a root here |
| `AMD/RootCA/AMDTPM 23452201D41C5AB064032BD23F158FEF.cer`, `AMD/RootCA/AMDTPM 264D39A23CEB5D5B49D610044EEBD121.cer` | AMD's own addresses, `http://ftpm.amd.com/pki/aia/<id>`, named in those 36 AMD intermediates (older fTPMs); downloaded 24 December 2026. Missing from the bundle. | self-signed; their keys verify all 36 of the bundle's AMD intermediates, so they are AMD's (a forged key could not) |

Refresh: when a maker adds a root (a PC's TPM shows `unknown_maker` in its Activity Log row, or the bundle changes),
download the bundle again, replace these folders, regenerate `SHA256SUMS` and update this table in the same pull
request (`docs/sop/thin-client-tpm.md`, section D).
