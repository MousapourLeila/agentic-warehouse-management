# Build and push orchestrator image to Artifact Registry.
# Usage: .\scripts\push_image.ps1 -ProjectId YOUR_PROJECT -Region europe-west2 -Tag demo1

param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,
    [string]$Region = "europe-west2",
    [string]$Tag = "demo1"
)

$ErrorActionPreference = "Stop"
$Image = "$Region-docker.pkg.dev/$ProjectId/warehouse/orchestrator:$Tag"

Write-Host "Configuring docker for Artifact Registry..."
gcloud auth configure-docker "$Region-docker.pkg.dev" --quiet

Write-Host "Building image..."
docker build -f deployment/docker/Dockerfile.cloudrun -t $Image .

Write-Host "Pushing $Image ..."
docker push $Image

Write-Host ""
Write-Host "Image pushed. Deploy with:"
Write-Host "  cd deployment/terraform"
Write-Host "  terraform apply -var=`"project_id=$ProjectId`" -var=`"region=$Region`" -var=`"image_tag=$Tag`""
