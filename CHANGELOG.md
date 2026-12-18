# Changelog

All notable changes are documented here. This file is maintained automatically by
[python-semantic-release](https://python-semantic-release.readthedocs.io/) from
[Conventional Commits](https://www.conventionalcommits.org/) — do not edit it by
hand, and never remove the marker below: new releases are inserted directly
underneath it.

<!-- version list -->

## v0.9.0 (2026-12-18)

### Features

- Check each code of a comma-joined filter value
  ([`4cf94e1`](https://github.com/tonyfujs/py-xcore/commit/4cf94e1454b1895d680d177f5a259977562825d5))

- Reject codes the dataflow does not have
  ([`5439b39`](https://github.com/tonyfujs/py-xcore/commit/5439b3945c46245b3a8678b6bc58d9da5d2a153e))


## v0.8.0 (2026-12-18)

### Bug Fixes

- Declare only the python versions that install
  ([`494e61c`](https://github.com/tonyfujs/py-xcore/commit/494e61cf64d5ab154e89d569998b4974d3e50300))

- Keep the partial item scheme refusal a plain ValueError
  ([`e5d8efe`](https://github.com/tonyfujs/py-xcore/commit/e5d8efe0dd5fa85c94445d2a41b1c79afa21ee98))

### Features

- Raise py-xcore errors for refused queries
  ([`c85a97d`](https://github.com/tonyfujs/py-xcore/commit/c85a97d84ba797f3f68f6daa7ed9a466f47e9f18))


## v0.7.0 (2026-12-08)

### Features

- Remove the upper bound on supported python versions
  ([`60eadee`](https://github.com/tonyfujs/py-xcore/commit/60eadee121a262e0f95503362674930316079a43))


## v0.6.0 (2026-11-27)

### Bug Fixes

- **client**: Ask for data in a locale pysdmx can read
  ([`c0c6c4d`](https://github.com/tonyfujs/py-xcore/commit/c0c6c4df4c89d5d88377e44d3f6fe431a08a6e73))

- **queries**: Validate a comma key as a union of whole keys
  ([`90b0f54`](https://github.com/tonyfujs/py-xcore/commit/90b0f5465bb2728083e93592cb41fe0b9b6aebd1))

### Features

- **client**: Add as_of to get_data
  ([`546f1c8`](https://github.com/tonyfujs/py-xcore/commit/546f1c85d372bc8498ced38af5c0129aa3e1ec92))


## v0.5.0 (2026-11-24)

### Features

- **client**: Return pysdmx's AvailabilityConstraint from get_availability
  ([`3504ae8`](https://github.com/tonyfujs/py-xcore/commit/3504ae89c430f362a941cf2be14626afff99bb09))

### Breaking Changes

- **client**: Get_availability returns pysdmx.model.AvailabilityConstraint and py_xcore.Availability
  is removed; import AvailabilityConstraint from py_xcore instead. Replace observation_count with
  obs_count and dataflow_urn with reference. The values of a component are in
  cube_region.key_values: build {kv.id: [v.value for v in kv.values] for kv in
  result.cube_region.key_values}. The time range is the time_range of the time dimension's key
  value, read as time_range.start_period.period and time_range.end_period.period. On xcore a query
  that matches nothing now has obs_count 0 and no key values. A zero-byte answer, a message with
  several cube regions, and a constraint whose role is not Actual now raise ServiceInternalError
  instead of being read.


## v0.4.0 (2026-11-24)

### Bug Fixes

- **deps**: Require pysdmx 1.23 and retire the workarounds it fixes
  ([`db5286f`](https://github.com/tonyfujs/py-xcore/commit/db5286f2ce66cd49d01186473d3de67badc4bd6c))

### Features

- Support python 3.14
  ([`ba6932a`](https://github.com/tonyfujs/py-xcore/commit/ba6932ae61b776885ee5fad479ece65d3139f39f))


## v0.3.0 (2026-11-19)

### Bug Fixes

- **transport**: Read an error body through a byte-order mark
  ([`3d11cb1`](https://github.com/tonyfujs/py-xcore/commit/3d11cb15e21910cc3ccf5f0f79a4d719a6d41aa3))

- **transport**: Reduce an html error page to its title
  ([`ee8171d`](https://github.com/tonyfujs/py-xcore/commit/ee8171d07c3a856fcbb743d71d03b9668b1bf5ee))

### Features

- **client**: Authenticate xcore writes with an api key
  ([`c166ed9`](https://github.com/tonyfujs/py-xcore/commit/c166ed96c650695a6cd8a13d27d5194660bbd3d5))

- **client**: Replace xcore structures by post
  ([`567441c`](https://github.com/tonyfujs/py-xcore/commit/567441c26e617f4c23e6ca4f1c6d8d26dd1b0083))

- **client**: Submit, replace and delete structures
  ([`e95bc9d`](https://github.com/tonyfujs/py-xcore/commit/e95bc9d7e26667c92ce7c7ca6532d6c85ffecfc5))

- **encode**: Serialise artefacts as an sdmx-json structure message
  ([`b74520f`](https://github.com/tonyfujs/py-xcore/commit/b74520fde4b24a082912e094e7eee49b0388b42c))

- **errors**: Add unauthorized, forbidden, conflict and partial-success errors
  ([`14ec17c`](https://github.com/tonyfujs/py-xcore/commit/14ec17c2cac38e8d62ec9c4ad14f473addd432be))

- **transport**: Send writes once, without redirects
  ([`18314a1`](https://github.com/tonyfujs/py-xcore/commit/18314a147ba7046dc616992e3ce6120cb71e01eb))


## v0.2.0 (2026-09-06)

### Bug Fixes

- Validate caller values that reach the request URL
  ([`35bfbba`](https://github.com/tonyfujs/py-xcore/commit/35bfbba4c19556c3a067e89d4fe2fff530f5209f))

- **availability**: Make the multi-region merge explicit
  ([`0a01b8a`](https://github.com/tonyfujs/py-xcore/commit/0a01b8a8aabc2a34ff373a29bb3013d43f021576))

- **client**: Stop citing D-04 for the 'all' version token
  ([`35c3f8b`](https://github.com/tonyfujs/py-xcore/commit/35c3f8b1f45f09d157beeca634958d1e0397bb24))

- **decode**: Reject undecodable bytes as an Invalid structure message
  ([`5086194`](https://github.com/tonyfujs/py-xcore/commit/50861949cac06f6ae8c9bbd60628578b5c6e701d))

- **queries**: Reject path values that would retarget the request
  ([`cff5299`](https://github.com/tonyfujs/py-xcore/commit/cff52999c9150ed01a34774269cf19fc905d0164))

- **queries**: Reject unusable keys and empty filter values
  ([`b6c7fb7`](https://github.com/tonyfujs/py-xcore/commit/b6c7fb7e6e42916f74dab6eedab84f52b4b0017b))

### Features

- Publish the client API and retire the template example
  ([`9c47ad8`](https://github.com/tonyfujs/py-xcore/commit/9c47ad82b691512c4262857b6baa68a705ab2fee))

- **availability**: Decode availability messages
  ([`c875dba`](https://github.com/tonyfujs/py-xcore/commit/c875dba4b730c02947f54bccafbb413cdb728196))

- **client**: Add data and availability queries
  ([`829739a`](https://github.com/tonyfujs/py-xcore/commit/829739a5460cbf32e656e10bc56d5a8b8770ae36))

- **client**: Add SdmxClient structure and schema queries
  ([`f03da24`](https://github.com/tonyfujs/py-xcore/commit/f03da2475cafa594032198ee4b227da137b62f6a))

- **client**: Add the XcoreClient profile
  ([`fe8e859`](https://github.com/tonyfujs/py-xcore/commit/fe8e859ece308d65b64c170afc062e8428354d95))

- **decode**: Parse structures, schemas and datasets with pysdmx
  ([`630d910`](https://github.com/tonyfujs/py-xcore/commit/630d9103578ae97df1ffe4598b95c42d55b9037b))

- **errors**: Add the ServiceError hierarchy
  ([`2b6714b`](https://github.com/tonyfujs/py-xcore/commit/2b6714be0db3a58fe8aad82f9f5a1485c5bed0d4))

- **queries**: Build SDMX-REST queries with generic validation
  ([`0ac2440`](https://github.com/tonyfujs/py-xcore/commit/0ac24409cb76d96d35671711dc77eab34d738be9))

- **transport**: Add the HTTP transport with tolerant error handling
  ([`4a2bc8d`](https://github.com/tonyfujs/py-xcore/commit/4a2bc8dff4417a0dc595921faea3a741bca19d48))


## v0.1.0 (2026-08-25)

- Initial Release
