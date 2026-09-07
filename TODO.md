# TO DO
Context: I have an SDMX API implementation that is now documented using openapi standard, and I need to create a Python client that will CRUD operations for this API. This Python client will then be used as a building for all data pipeline work, pushing and pulling structures and data to the API.

# Deliverable
A fully functional Python client to the SDMX REST API described in the openapi.yaml. This client is meant to be used in production, and therefore needs to be fully robust and unit tested.
A few important points:
- The client will prioritise the use of Python data structure (in particular, SDMX data responses will be read and parsed as Python data.frames)
- The client will also leverage functions and structures from the pysdmx package.
- CRITICAL: DO NOT REINVENT THE WHEEL. If functions or features already exist in pysdmx, use them.

# Resources
- Example of existing dataset and structure in the API for testing
  - example of data endpoint: https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?attributes=all&measures=all&dimensionAtObservation=AllDimensions&limit=100
  - example of structure endpoint: https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
- Open-api specs can be found under docs/api
- Available skills:
  - docs/openapi
  - docs/sdmx-api
  - docs/ sdmx-json
