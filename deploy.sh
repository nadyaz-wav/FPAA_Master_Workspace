#!/bin/bash
# ./deploy.sh acmecorp-123 acme_financial_data

# Exit immediately if a command fails
set -e 

echo "===================================================="
echo "🚀 FP&A AI PIPELINE: SINGLE-TENANT DEPLOYMENT"
echo "===================================================="

# 1. Ask for the Target GCP Project ID AND the Dataset Name
if [ -z "$1" ] || [ -z "$2" ]; then
  echo "❌ Error: Missing arguments."
  echo "Usage: ./deploy.sh <customer-project-id> <custom_dataset_name>"
  echo "⚠️ Note: BigQuery datasets can only use letters, numbers, and underscores (no hyphens!)."
  exit 1
fi

PROJECT_ID=$1
DATASET_ID=$2
REGION="asia-southeast1" 
RAW_BUCKET="${PROJECT_ID}-fpa-raw-data"

echo "🎯 Setting active project to: $PROJECT_ID..."
gcloud config set project $PROJECT_ID

# 2. Enable Required Google Cloud APIs
echo "🔌 Enabling Google Cloud APIs (This takes a minute)..."
gcloud services enable \
    run.googleapis.com \
    cloudfunctions.googleapis.com \
    storage.googleapis.com \
    bigquery.googleapis.com \
    secretmanager.googleapis.com \
    cloudscheduler.googleapis.com \
    eventarc.googleapis.com

# 3. Provision Core Storage & Databases
echo "🪣 Creating GCS Raw Data Bucket ($RAW_BUCKET)..."
# Check if bucket exists, if not, create it
gcloud storage buckets describe gs://$RAW_BUCKET || gcloud storage buckets create gs://$RAW_BUCKET --location=$REGION

echo "📊 Creating BigQuery Dataset ($DATASET_ID)..."
# Check if dataset exists, if not, create it
bq show ${PROJECT_ID}:${DATASET_ID} || bq mk --location=$REGION --dataset ${PROJECT_ID}:${DATASET_ID}

# 4. Inject Google Drive Credentials (Manual Checkpoint)
echo "===================================================="
echo "🔐 GOOGLE DRIVE AUTHENTICATION"
echo "===================================================="
echo "Please enter the path to the locally generated rclone.conf file (e.g., ./rclone.conf):"
read CONFIG_PATH

if [ ! -f "$CONFIG_PATH" ]; then
    echo "❌ Error: Could not find rclone.conf at $CONFIG_PATH"
    exit 1
fi

echo "📦 Uploading config to GCP Secret Manager..."
# Creates the secret and adds the first version
gcloud secrets create rclone-conf --replication-policy="automatic" || true
gcloud secrets versions add rclone-conf --data-file="$CONFIG_PATH"

# Grant the default compute service account access to read this secret
PROJECT_NUM=$(gcloud projects describe $PROJECT_ID --format="value(projectNumber)")
gcloud secrets add-iam-policy-binding rclone-conf \
    --member="serviceAccount:${PROJECT_NUM}-compute@developer.gserviceaccount.com" \
    --role="roles/secretmanager.secretAccessor"

# 5 & 6. Deploy rclone Jobs & Configure Dynamic Schedulers
echo "===================================================="
echo "⚙️ DEPLOYING EXTRACTION JOBS & SCHEDULERS"
echo "===================================================="
cd rclone_jobs

# Iterate over every .yaml file found in the folder
for YAML_FILE in *.yaml; do
  
  # Failsafe: If no yaml files exist, skip the loop
  [ -e "$YAML_FILE" ] || continue
  
  # Extract the job name by removing the '.yaml' extension 
  # (e.g., 'drive-sync-payroll.yaml' becomes 'drive-sync-payroll')
  JOB_NAME="${YAML_FILE%.yaml}"
  
  echo "----------------------------------------------------"
  echo "🚀 Deploying Job: $JOB_NAME"
  gcloud run jobs replace $YAML_FILE --region=$REGION
  
  # Ask the engineer for the cron schedule for this specific job
  echo "⏰ Enter the cron schedule for $JOB_NAME."
  echo "   (Press [ENTER] to use the default: '0 0 1 * *' - 1st of every month)"
  read -p "   Schedule: " USER_SCHEDULE
  
  # If the user presses Enter without typing anything, apply the default
  if [ -z "$USER_SCHEDULE" ]; then
      USER_SCHEDULE="0 0 1 * *"
      echo "   Using default schedule: $USER_SCHEDULE"
  fi
  
  # Create the Cloud Scheduler trigger (or update it if it already exists)
  echo "   Linking Scheduler..."
  gcloud scheduler jobs create http ${JOB_NAME}-scheduler \
      --schedule="$USER_SCHEDULE" \
      --uri="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT_ID}/jobs/${JOB_NAME}:run" \
      --http-method=POST \
      --oauth-service-account-email="${PROJECT_NUM}-compute@developer.gserviceaccount.com" \
      --location=$REGION || \
  gcloud scheduler jobs update http ${JOB_NAME}-scheduler \
      --schedule="$USER_SCHEDULE" \
      --location=$REGION
      
done

cd ..

# 7. Deploy the AI Ingestor (Event-Driven Cloud Function)
echo "🤖 Deploying the AI Ingestor Cloud Function..."
cd fpa_ai_ingestor
gcloud functions deploy fpa-ai-ingestor \
    --gen2 \
    --runtime=python311 \
    --region=$REGION \
    --source=. \
    --entry-point=main \
    --trigger-bucket=$RAW_BUCKET \
    --set-env-vars DATASET_ID=$DATASET_ID \
    --timeout=600 \
    --memory=1024MB
cd ..

# ====================================================
# PHASE 2: AGENTIC AI BACKEND (ADK)
# ====================================================
echo "🗣️ Deploying the AI Agentic Backend..."

# 1. Define your dynamic names using the client's Project ID
AGENT_IMAGE_NAME="${PROJECT_ID}-agent-image"
AGENT_SERVICE_NAME="${PROJECT_ID}-backend"

# Navigate into your local folder (this stays the same on your laptop)
cd fpaa-agent-engine

# The URL now dynamically updates to the client's custom name
IMAGE_URL="gcr.io/${PROJECT_ID}/${AGENT_IMAGE_NAME}"

# 8. Build the Docker Image via Cloud Build
echo "🔨 Building Agent Docker Image: $AGENT_IMAGE_NAME..."
gcloud builds submit --tag $IMAGE_URL

# 9. Deploy the built image to Cloud Run
echo "🚀 Deploying Agent to Cloud Run as: $AGENT_SERVICE_NAME..."
gcloud run deploy $AGENT_SERVICE_NAME \
  --image $IMAGE_URL \
  --platform managed \
  --region $REGION \
  --allow-unauthenticated \
  --command "/code/.venv/bin/uvicorn" \
  --args "app.fast_api_app:app,--host,0.0.0.0,--port,8080"

# Back out to the root workspace
cd ..

echo "===================================================="
echo "✅ DEPLOYMENT COMPLETE FOR $PROJECT_ID!"
echo "The base is built. You can now proceed to HITL mapping."
echo "===================================================="