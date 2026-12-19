# Connector API reference

Per-language API surfaces, parsed from the connector sources rather than
transcribed, so they cannot drift.

| Language | Connector methods | Factories | DPM symbols | Package |
|---|---|---|---|---|
| [TypeScript](typescript.md) | 13 | 89 | 23 | `@siol-data/linkml-connector-dfc-v2.0` |
| [Ruby](ruby.md) | 21 | 0 | 11 | `dfc-linkml-connector-dfc-v2.0` |
| [PHP](php.md) | 20 | 89 | 13 | `siol-data/dfc-connector-dfc-v2.0` |

Ruby has no `createX` factories. That is the one structural difference
between the three, and it is deliberate: Ruby's model classes are
constructible directly, and adding 89 delegating methods to the connector
would have hidden that.

The DPM symbols are the hand-written authorization types, counted from each
package's public surface (TypeScript's `dpm/index.ts` exports, Ruby's
`lib/dpm.rb` requires, PHP's `src/Dpm/`). They are not generated from the
schema; see [Authorization](../../concepts/authorization.md).

## Shared behaviour

All three connectors honour the same contract. See the
[SDK contract](../../sdk-contract.md) for the guarantees, and
[concepts](../../concepts/index.md) for the reasoning behind them.
