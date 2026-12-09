# Training data

Phase 4 uses Tiago Almeida and José María Gómez Hidalgo's 2011 SMS Spam Collection, published by UCI under CC BY 4.0. The downloaded file contained 4,827 ham and 747 spam records. The [manifest](manifest.json) records provenance, changes and actual checksums. The classifier learns the corpus's spam labels. [Dataset record](https://archive.ics.uci.edu/dataset/228/sms%2Bspam%2Bcollection) · [License](https://creativecommons.org/licenses/by/4.0/)

Use the official archive and extract only `SMSSpamCollection` to `datasets/raw/`. Compare its SHA-256 to the manifest. The raw messages and all intermediate dataset directories remain ignored. The training process works in memory, masks links and likely identifiers for modeling, and records only aggregate results and split digests. The generated model stays local because its vocabulary can contain fragments of training text. No submitted application messages are collected for training.
