# Experimental data and input fingerprints

`data/input_sources.json` records the download URLs, exact filenames, byte counts and SHA-256 values of the raw files used in the experiments. `data/prepared_inputs.csv` gives the expected hashes and row counts for the default mining inputs and their published variants. D12 is included locally. Download the original full data from their providers.

| Dataset and citation | File in this workflow | Mining or prediction input |
|---|---|---|
| Chen, Beijing PM2.5, UCI | `data/raw/beijing_pm25.csv` from `PRSA_data_2010.1.1-2014.12.31.csv` | Hourly temperature with aligned PM2.5 as a contextual utility proxy. [UCI record and download](https://archive.ics.uci.edu/dataset/381/beijing%2Bpm2%2B5%2Bdata). |
| Hébrail and Bérard, Individual Household Electric Power Consumption, UCI | `data/raw/household_power_consumption.txt` | Voltage and aligned active energy estimated in Wh per minute. [UCI record and download](https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption). |
| Max Planck Institute for Biogeochemistry weather station, Jena 2009–2016 distribution | `data/raw/jena_climate_2009_2016.csv` | Temperature and relative humidity within the longest regular observed 10-minute run. [TensorFlow documentation and archive instructions](https://www.tensorflow.org/tutorials/structured_data/time_series), [station source](https://www.bgc-jena.mpg.de/wetter/). |
| Candanedo, Appliances Energy Prediction, UCI | `data/raw/energydata_complete.csv` | T2 temperature and reported appliance Wh on a 10-minute grid. [UCI record and download](https://archive.ics.uci.edu/dataset/374/appliances-energy-prediction). |
| Murray and Stankovic, REFIT Electrical Load Measurements (Cleaned) | `data/raw/refit_5063428/CLEAN_House1.csv` and the equivalent House 2 and House 3 files | Aggregate power and energy estimated from nine submeter channels. The registered model uses six future 10-minute bins for the target. [Zenodo file downloads and published MD5 values](https://zenodo.org/records/5063428), [dataset paper](https://doi.org/10.1038/sdata.2016.122). |

Use these commands to fetch or verify local files. Existing files are verified before reuse. If a provider's site cannot be reached by the downloader, download the exact original file or extract the named archive member manually and use `--verify-only` for that group.

```text
python -X utf8 scripts/fetch_inputs.py mining
python -X utf8 scripts/fetch_inputs.py appliances
python -X utf8 scripts/reviewer_dec_refit_download.py --rawdir data/raw/refit_5063428
python -X utf8 scripts/fetch_inputs.py refit --verify-only
```

UCI and Zenodo provide the attribution and terms for their records. The Jena raw archive is obtained via the cited provider distribution. The artifact contains derived tables and the illustrative D12 dataset, while the full third-party datasets remain with their providers. Close any CSV that a spreadsheet program is writing before computing its checksum.
