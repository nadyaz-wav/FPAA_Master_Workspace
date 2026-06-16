# main.py 

import functions_framework
from google.cloud import storage
import json
import pandas as pd
from architect import analyze_csv_and_build_schema
from builder import build_and_load_table

@functions_framework.cloud_event
def ai_csv_router(cloud_event):
    """The Traffic Controller: Routes new files, detects schema drift, and triggers Builder."""
    data = cloud_event.data
    bucket_name = data["bucket"]
    file_name = data["name"]
    
    if not file_name.lower().endswith(".csv"):
        print(f"⏭️ Skipping non-CSV file: {file_name}")
        return
        
    try:
        folder_prefix = file_name.split('/')[0]
        if folder_prefix == file_name:
            raise IndexError
    except IndexError:
        print(f"⚠️ File {file_name} is in root. Skipping. Please place in a folder (e.g., POS/).")
        return

    storage_client = storage.Client()
    bucket = storage_client.bucket(bucket_name)
    schema_blob = bucket.blob(f"{folder_prefix}/schema.json")
    
    gcs_uri = f"gs://{bucket_name}/{file_name}"
    schema_json_str = None
    needs_ai = True 

    # DRIFT DETECTOR
    if schema_blob.exists():
        print(f"🔍 Found existing schema for '{folder_prefix}'. Checking for schema drift...")
        schema_json_str = schema_blob.download_as_text()
        existing_schema = json.loads(schema_json_str)
        expected_columns = {col["name"] for col in existing_schema.get("bq_schema", [])}
        
        try:
            df_headers = pd.read_csv(gcs_uri, nrows=0)
            actual_columns = set(df_headers.columns.str.strip().str.lower().str.replace(' ', '_'))
            
            if expected_columns == actual_columns:
                print("✅ Columns match perfectly. No drift detected. Skipping AI.")
                needs_ai = False
            else:
                print("⚠️ Schema drift detected! Routing to AI Architect...")
                needs_ai = True
                
        except Exception as e:
            print(f"⚠️ Could not read CSV headers: {e}. Defaulting to AI Architect.")
            needs_ai = True

    # PATH A: CALL THE AI
    if needs_ai:
        try:
            schema_json_str = analyze_csv_and_build_schema(gcs_uri, file_name)
            schema_blob.upload_from_string(schema_json_str, content_type="application/json")
            print(f"💾 Saved updated schema to gs://{bucket_name}/{folder_prefix}/schema.json")
        except Exception as e:
            print(f"❌ AI Architect Failed: {e}")
            return
        
    # PATH B: THE MUSCLE
    print(f"🏗️ Passing {file_name} to Builder...")
    try:
        build_and_load_table(gcs_uri, file_name, schema_json_str)
        print("🎉 Pipeline Complete!")
    except Exception as e:
        print(f"❌ Builder Failed: {e}")