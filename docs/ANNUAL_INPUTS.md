# Annual flight files

We now have the five annual Parquet files from the [Kaggle flight delay dataset](https://www.kaggle.com/datasets/robikscube/flight-delay-dataset-20182022). We downloaded 2018–2021 and kept the 2022 file used in the pilot. The five files contain **29,193,782 source records**. The proposal estimated about 31.7 million records. We will use the measured total for these files and check monthly coverage during the schema audit. Our [interim delay results](SCHEDULED_GAP_RESULTS.md) still cover January–July 2022.

| Year | First date | Last date | Rows | Parquet bytes |
|---:|---|---|---:|---:|
| 2018 | 2018-01-01 | 2018-12-31 | 5,689,512 | 225,777,898 |
| 2019 | 2019-01-01 | 2019-12-31 | 8,091,684 | 308,671,315 |
| 2020 | 2020-01-01 | 2020-12-31 | 5,022,397 | 183,133,540 |
| 2021 | 2021-01-01 | 2021-12-31 | 6,311,871 | 243,000,818 |
| 2022 | 2022-01-01 | 2022-07-31 | 4,078,318 | 149,648,506 |

We checked each extracted file against its byte count in Kaggle's file listing. We opened each Parquet in DuckDB, counted the rows and checked the range and completeness of FlightDate. These hashes identify the local input files for the next stage.

| File | SHA-256 |
|---|---|
| Combined_Flights_2018.parquet | `03f9bfe09747752be2d1a170df4e7bf8c8be137dffcb3f4c7d43ac485782aa85` |
| Combined_Flights_2019.parquet | `907ac5cc345dfa13dd3d66c4701cddefa664d4950c6b0c711c0ca90f1b27f96a` |
| Combined_Flights_2020.parquet | `8a395b1f7efb3ce9abcb65005954ab4cbc6b2a3cc2e3c0e9a5561d627dd1b7d7` |
| Combined_Flights_2021.parquet | `0657ee63515ad12ef7781ecd9a16365e557d89fc11a530724d09bf407d523bc2` |
| Combined_Flights_2022.parquet | `89eac402d3d9b454c88597ed2b6fca1d8169738f698871ad7b20ad9fb5ca554f` |

To reproduce the inventory, download the listed Parquet files from the dataset page, extract them into `data/raw/`, and compare their hashes with this table. From the project root on macOS or Linux:

```sh
shasum -a 256 data/raw/Combined_Flights_*.parquet
```

The [annual schema and coverage audit](ANNUAL_SCHEMA.md) compares the five files before year/month partitioning.
