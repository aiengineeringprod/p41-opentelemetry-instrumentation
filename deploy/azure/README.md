# Azure deployment (sketch, not validated)

`main.bicep` describes Container Apps (API internal, UI external), PostgreSQL Flexible Server 16 and Log Analytics.
It was not compiled or deployed in this build, because no Azure CLI or Bicep toolchain was available.

Before use:

1. `az bicep build --file deploy/azure/main.bicep` and fix any findings.
2. Pass `authKeysJson` and `postgresAdminPassword` from Key Vault, never from a committed file.
3. Set `otlpEndpoint` to a collector you run, or leave it empty to skip export.
4. Azure OpenAI is not wired. The default `MODEL_PROVIDER=fixture` runs with no network call.
