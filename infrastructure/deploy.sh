#!/usr/bin/env bash
# Deploy CareerPrep AI to Azure Container Apps with Key Vault + Cosmos DB + Managed Identity.
# Run from the project root in Azure Cloud Shell or any shell where `az login` is done.
# NOTE: review the variables first; names for Cosmos / Container Apps must be globally unique.
set -euo pipefail

RG=careerprep-rg
LOC=eastus
ACR=careerprepacr
KV=careerprep-kv
COSMOS=careerprep-cosmos-$RANDOM          # must be globally unique; save this name
CAENV=careerprep-env
APP=careerprep-api
OPENAI_ENDPOINT="${OPENAI_ENDPOINT:?set OPENAI_ENDPOINT, e.g. https://xxx.openai.azure.com/}"
OPENAI_RESOURCE="${OPENAI_RESOURCE:?set OPENAI_RESOURCE (the Azure OpenAI resource name)}"

SUB=$(az account show --query id -o tsv)
ME=$(az ad signed-in-user show --query id -o tsv)

echo "== Cosmos DB (serverless) =="
az cosmosdb create -g $RG -n $COSMOS --locations regionName=$LOC --capabilities EnableServerless -o none
COSMOS_ENDPOINT=$(az cosmosdb show -g $RG -n $COSMOS --query documentEndpoint -o tsv)
COSMOS_ID=$(az cosmosdb show -g $RG -n $COSMOS --query id -o tsv)

echo "== Key Vault: allow me to write secrets, store the API key =="
KV_ID=$(az keyvault show -n $KV -g $RG --query id -o tsv)
az role assignment create --assignee "$ME" --role "Key Vault Secrets Officer" --scope "$KV_ID" -o none || true
sleep 30   # role propagation
API_KEY=$(python3 -c "import secrets;print(secrets.token_urlsafe(32))")
az keyvault secret set --vault-name $KV --name careerprep-api-key --value "$API_KEY" -o none
echo ">>> Your connector API key (also saved in Key Vault as careerprep-api-key): $API_KEY"

echo "== Build image in ACR =="
az acr build -r $ACR -t careerprep-api:latest .

echo "== Container Apps environment + app (placeholder image first) =="
az containerapp env create -g $RG -n $CAENV -l $LOC -o none
az containerapp create -g $RG -n $APP --environment $CAENV \
  --image mcr.microsoft.com/k8se/quickstart:latest --target-port 80 --ingress external \
  --system-assigned -o none
PRINCIPAL=$(az containerapp show -g $RG -n $APP --query identity.principalId -o tsv)

echo "== Role assignments for the app's managed identity =="
ACR_ID=$(az acr show -n $ACR --query id -o tsv)
OPENAI_ID=$(az cognitiveservices account show -g $RG -n $OPENAI_RESOURCE --query id -o tsv)
az role assignment create --assignee "$PRINCIPAL" --role AcrPull --scope "$ACR_ID" -o none
az role assignment create --assignee "$PRINCIPAL" --role "Key Vault Secrets User" --scope "$KV_ID" -o none
az role assignment create --assignee "$PRINCIPAL" --role "Cognitive Services OpenAI User" --scope "$OPENAI_ID" -o none
# Cosmos DB data-plane role: Built-in Data Contributor
az cosmosdb sql role assignment create -g $RG -a $COSMOS \
  --role-definition-id 00000000-0000-0000-0000-000000000002 \
  --principal-id "$PRINCIPAL" --scope "$COSMOS_ID" -o none
# Cosmos database/container creation by the app needs the account to allow it:
az cosmosdb sql database create -g $RG -a $COSMOS -n careerprep -o none
az cosmosdb sql container create -g $RG -a $COSMOS -d careerprep -n sessions --partition-key-path /id --ttl 604800 -o none
az cosmosdb sql container create -g $RG -a $COSMOS -d careerprep -n user_profiles --partition-key-path /id -o none
sleep 30

echo "== Deploy real image =="
az containerapp registry set -g $RG -n $APP --server $ACR.azurecr.io --identity system -o none
az containerapp update -g $RG -n $APP \
  --image $ACR.azurecr.io/careerprep-api:latest \
  --set-env-vars \
    AZURE_OPENAI_ENDPOINT="$OPENAI_ENDPOINT" \
    CHAT_DEPLOYMENT=gpt-4.1-mini EMBED_DEPLOYMENT=text-embedding-3-small \
    KEY_VAULT_URL="https://$KV.vault.azure.net/" \
    COSMOS_ENDPOINT="$COSMOS_ENDPOINT" -o none
az containerapp ingress update -g $RG -n $APP --target-port 8000 -o none

FQDN=$(az containerapp show -g $RG -n $APP --query properties.configuration.ingress.fqdn -o tsv)
echo
echo "Deployed: https://$FQDN"
echo "Health:   https://$FQDN/health"
echo "Put '$FQDN' into the 'host:' line of infrastructure/connector/careerprep-openapi.yaml"
echo
echo "Also store your OpenAI key in Key Vault only if you do not use Managed Identity:"
echo "  az keyvault secret set --vault-name $KV --name openai-key --value <key>"
