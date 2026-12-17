param(
    [Parameter(Mandatory)][string]$ResourceGroup,
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9-]{2,19}$')][string]$Prefix,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9]{5,50}$')][string]$RegistryName
)
$ErrorActionPreference = 'Stop'
az deployment group create --resource-group $ResourceGroup --name "$Prefix-infra" --template-file (Join-Path $PSScriptRoot 'infra.bicep') --parameters "prefix=$Prefix" "registryName=$RegistryName" --query 'properties.outputs' --output json
if ($LASTEXITCODE -ne 0) { throw 'Nie udało się przygotować infrastruktury Lab 10.' }
