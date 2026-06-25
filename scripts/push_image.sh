#!/usr/bin/env bash
# Build and push orchestrator image to Artifact Registry.
# Usage: ./scripts/push_image.sh YOUR_PROJECT_ID [region] [tag]

set -euo pipefail

PROJECT_ID="${1:?Project ID required}"
REGION="${2:-europe-west2}"
TAG="${3:-demo1}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/warehouse/orchestrator:${TAG}"

gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet
docker build -f deployment/docker/Dockerfile.cloudrun -t "${IMAGE}" .
docker push "${IMAGE}"

echo ""
echo "Image pushed: ${IMAGE}"
echo "Deploy: cd deployment/terraform && terraform apply -var=project_id=${PROJECT_ID} -var=region=${REGION} -var=image_tag=${TAG}"
