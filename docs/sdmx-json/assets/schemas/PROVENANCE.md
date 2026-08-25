# Provenance

The three JSON Schemas in this directory and the message samples in `../samples/`
(except `invalid-example.json`, which is hand-made for negative testing) are **verbatim,
unmodified copies** of the normative artefacts maintained by the SDMX Technical Working
Group in https://github.com/sdmx-twg/sdmx-json (© SDMX, https://www.sdmx.org/).

- Copied from repository commit: `faa661d2247b9914052c76a5dabafd5990493f5a`
- Format version: SDMX-JSON 2.1.0 (SDMX 3.1 Information Model)
- Canonical published schemas: https://json.sdmx.org

To refresh after an upstream release, run from the sdmx-json repository root:

```bash
cp data-message/tools/schemas/sdmx-json-data-schema.json \
   structure-message/tools/schemas/sdmx-json-structure-schema.json \
   metadata-message/tools/schemas/sdmx-json-metadata-schema.json \
   skills/sdmx-json/assets/schemas/
cp data-message/samples/exr/exr-time-series.json data-message/samples/exr/exr-flat.json \
   data-message/samples/exr/exr-action-delete.json data-message/samples/agri.json \
   data-message/samples/constructed-sample-full.json skills/sdmx-json/assets/samples/
python3 skills/sdmx-json/scripts/flatten_data_message.py --self-test
```

Then update the commit hash above.
