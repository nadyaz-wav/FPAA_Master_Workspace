# builder.py 

import json
import pandas as pd
import os
import uuid
from decimal import Decimal
from google.cloud import bigquery

def build_and_load_table(gcs_uri: str, file_name: str, schema_json_str: str):
    """
    Takes the AI-generated JSON schema, applies dynamic cleaning rules, 
    and loads the CSV data into BigQuery.
    """
    print(f"🏗️ Builder starting for: {file_name}")
    
    # 1. Parse the AI's JSON Blueprint
    config = json.loads(schema_json_str)
    
    bq_client = bigquery.Client()
    dataset_id = os.environ.get("DATASET_ID", "fpaa_ai_dataset")
    table_id = f"{bq_client.project}.{dataset_id}.{config['table_name']}"
    
    # 2. Reconstruct the BigQuery Schema Objects
    bq_schema = []
    for field in config["bq_schema"]:
        bq_schema.append(bigquery.SchemaField(field["name"], field["bq_type"]))
    
    # Add our mandatory metadata columns
    bq_schema.append(bigquery.SchemaField("month_period", "DATE"))
    bq_schema.append(bigquery.SchemaField("created_at", "TIMESTAMP"))
    bq_schema.append(bigquery.SchemaField("updated_at", "TIMESTAMP"))
    bq_schema.append(bigquery.SchemaField("source_file", "STRING"))

    # 3. Read the Full CSV
    print("📥 Loading and cleaning data...")
    df = pd.read_csv(gcs_uri)
    df.columns = df.columns.str.strip().str.lower().str.replace(' ', '_')
    
    # Add Source File Tag
    df['source_file'] = file_name

    # 4. Apply Dynamic Cleaning Rules
    for field in config["bq_schema"]:
        col_name = field["name"]
        
        # --- STRING SANITIZATION (The Join Protector) ---
        if field["bq_type"] == 'STRING' and col_name in df.columns:
            df[col_name] = (
                df[col_name]
                .astype(str)
                .replace('nan', None) # Handle pandas 'nan' strings
                .str.strip() 
                .str.upper() 
                .str.replace(r'\s+', ' ', regex=True)
            )

    # --- DYNAMIC ID GENERATION ---
    id_col = config["id_column"]
    if id_col == 'generate_uuid':
        target_id_name = config.get("table_name", "row").lower() + "_id"
        print(f"Generating new UUIDs for: {target_id_name}")
        df[target_id_name] = [str(uuid.uuid4()) for _ in range(len(df))]
    elif id_col in df.columns:
        df[id_col] = df[id_col].astype(str)

    # --- DATE & NUMERIC CLEANING (Matches original Cloud Function) ---
    date_col = config["date_column"]
    if date_col != 'none' and date_col in df.columns:
        df[date_col] = pd.to_datetime(df[date_col], errors='coerce')
        df['month_period'] = df[date_col].dt.to_period('M').dt.to_timestamp()

    target_numeric_cols = config.get("numeric_cols", [])
    for col in target_numeric_cols:
        if col in df.columns:
            # Removes $, commas, and converts to Decimal for BQ NUMERIC type
            df[col] = df[col].apply(lambda x: Decimal(str(x).replace('$', '').replace(',', '')) if pd.notnull(x) else None)

    # --- INTRA-FILE DUPLICATE HANDLING (row level duplicate issue based on unique identifier)---
    id_col = config["id_column"]
    
    # If the file has a natural primary key (like a Transaction ID), drop duplicates based on that.
    if id_col != 'generate_uuid' and id_col in df.columns:
        initial_row_count = len(df)
        # keep='last' assumes the bottom-most row in the CSV is the most updated version of that record
        df = df.drop_duplicates(subset=[id_col], keep='last') 
        dropped_count = initial_row_count - len(df)
        if dropped_count > 0:
            print(f"⚠️ Dropped {dropped_count} duplicate records found inside the CSV based on {id_col}.")
            
    # If there is no primary key, drop exact duplicate rows where every single column matches.
    elif id_col == 'generate_uuid':
        initial_row_count = len(df)
        df = df.drop_duplicates(keep='first')
        dropped_count = initial_row_count - len(df)
        if dropped_count > 0:
            print(f"⚠️ Dropped {dropped_count} exact duplicate rows found inside the CSV.")

    current_time = pd.Timestamp.now()
    df['created_at'] = current_time
    df['updated_at'] = current_time

    # 5. Clean Up Old Records (idempotency - checks if file name is same as previously added. if yes, removes all records from previous file)
    delete_query = f"DELETE FROM `{table_id}` WHERE source_file = '{file_name}'"
    try:
        bq_client.query(delete_query).result()
        print(f"🧹 Cleaned up old records for: {file_name}")
    except Exception:
        print("ℹ️ Table likely doesn't exist yet. Proceeding to create/load.")

    # 6. Load to BigQuery
    print(f"🚀 Uploading {len(df)} rows to {table_id}...")
    job_config = bigquery.LoadJobConfig(
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        schema=bq_schema,
        schema_update_options=[bigquery.SchemaUpdateOption.ALLOW_FIELD_ADDITION] 
    )

    # Create table in BQ if does not exist
    job = bq_client.load_table_from_dataframe(df, table_id, job_config=job_config)
    job.result() 

    print(f"✅ Success! Loaded {job.output_rows} rows into BigQuery.")
    return True