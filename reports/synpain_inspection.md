# SynPAIN M0 inspection

**M0 passed.** All 5,355 unique composites decoded successfully. The pinned local snapshot contains 5,355 files in Images plus 40 matching video-source copies. All copies matched by filename and SHA-256 and were counted once. The 5,355 .jpg filenames contain 5,027 PNG and 328 JPEG images.

## Release and acquisition scope

The repository lists the MIT licence and shows revision `e32588c3590c1d82678b802167ecdfcc0dd7974d` on the main branch. The release notes specify 5,315 pair JPEGs under `SynPain/Images/` and 40 under `SynPain/Videos/`. These 5,355 composites contain 10,710 portraits. The acquisition allowlist includes the three metadata files and the two directories' still images. The generic dataset viewer displays a single class and a smaller row count. The Hub tree and validated release filenames are the inventory and label sources for acquisition. [Repository](https://huggingface.co/datasets/TaatiTeam/SynPAIN/tree/main) · [Revision](https://huggingface.co/datasets/TaatiTeam/SynPAIN/commit/e32588c3590c1d82678b802167ecdfcc0dd7974d) · [Dataset card](https://huggingface.co/datasets/TaatiTeam/SynPAIN) · [Release notes](https://huggingface.co/datasets/TaatiTeam/SynPAIN/blob/main/SynPain/SynPain.txt)

The 10-digit ID encodes expression, gender, age bracket, ethnicity, and a five-digit identity serial. The filename repeats expression, gender and age. `Pain` maps to 1 and `NoPain` maps to 0 for the expressive portrait. The left portrait is neutral and is the paired baseline. The validator cross-checks the tokens and records the crop boundaries. The notes and paper distinguish five ethnicity groups, two age brackets, two genders and two expression categories. [Release notes](https://huggingface.co/datasets/TaatiTeam/SynPAIN/blob/main/SynPain/SynPain.txt) · [Paper, sections III–IV](https://arxiv.org/html/2507.19673v1#S3)

## Published fold table

The public fold table contained 5,355 IDs, with no repeated full ID or identity serial. The paper uses five-fold cross-validation with 60/20/20 train, validation and test assignments. The fixed assignment below keeps both XGBoost variants on the same partitions. Counts are derived from the published IDs. Local manifest counts match the official folds. [Published folds](https://huggingface.co/datasets/TaatiTeam/SynPAIN/blob/main/SynPain/SynPain_folds.txt) · [Paper, section IV](https://arxiv.org/html/2507.19673v1#S4)

| Official folds | Verified split | Pain | NoPain | Pairs |
| --- | --- | ---: | ---: | ---: |
| 1–3 | Train | 1,641 | 1,572 | 3,213 |
| 4 | Validation | 547 | 524 | 1,071 |
| 5 | Test | 548 | 523 | 1,071 |
| Total | | 2,736 | 2,619 | 5,355 |

The leakage check uses declared identities and exact decoded crop hashes. The authors report that some distinct synthetic identities have very similar appearances, so nominally disjoint identities can still look alike. The labels describe generated expressions. This dataset does not establish clinical validity. [Paper, sections III-C and VII](https://arxiv.org/html/2507.19673v1#S3.SS3)

## Local results

Every composite measured 1,312 × 736 pixels. The 10,710 crops measured 656 × 736 pixels each. The unique manifest contains zero exact duplicate portraits or files and zero overlapping identity IDs between splits. I reviewed one pair per demographic and expression combination on the [contact sheet](synpain_contact_sheet.png) and confirmed the expected left and right layout. The [validation report](dataset_validation.json) records the checksums, counts and source copies.
