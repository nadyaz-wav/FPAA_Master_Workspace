# architect.py 

import pandas as pd
import instructor
import os
from google import genai
from pydantic import BaseModel, Field
from typing import List

# ==============================================================================
# 1. THE SAFETY LAYER (Pydantic Layer) 
# ==============================================================================
class ColumnDefinition(BaseModel):
    name: str = Field(description="The exact header name from the CSV, lowercased with spaces replaced by underscores.")
    bq_type: str = Field(description="The BigQuery data type. MUST be one of: STRING, NUMERIC, INTEGER, FLOAT64, DATE, TIMESTAMP, BOOLEAN.")

class TableConfiguration(BaseModel):
    table_name: str = Field(description="A clean, logical name for the BigQuery table (e.g., POS, Expenses, Forecast).")
    id_column: str = Field(description="The name of the column that serves as the unique transaction/row ID. If none exists, output 'generate_uuid'.")
    date_column: str = Field(description="The name of the primary date or timestamp column for the record. If none exists, output 'none'.")
    numeric_cols: List[str] = Field(description="A list of all columns containing monetary values, metrics, or quantities that should be treated as numbers.")
    
    # [FIX 1] Changed 'schema' to 'bq_schema' to avoid Pydantic conflict
    bq_schema: List[ColumnDefinition] = Field(description="The full list of columns and their BigQuery types.")

# ==============================================================================
# 2. THE AI SCHEMATIZER
# ==============================================================================
def analyze_csv_and_build_schema(gcs_uri: str, file_name: str) -> str:
    print(f"🧠 Architect analyzing: {gcs_uri}")
    
    try:
        df = pd.read_csv(gcs_uri, nrows=10)
        df.columns = df.columns.str.strip().str.lower().str.replace(' ', '_')
    except Exception as e:
        raise Exception(f"Failed to read CSV at {gcs_uri}: {e}")

    data_sample = df.to_markdown(index=False)

    # Explicitly initialize Vertex AI configuration
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT", "strong-kit-475107-k1") 
    
    client = genai.Client(
        vertexai=True,
        project=project_id,
        location="asia-southeast1" # Hardcoded to match Cloud Run region
    )
    
    instructor_client = instructor.from_genai(client)

    prompt = f"""
    You are an Expert Enterprise Data Engineer. 
    Analyze the following 10 rows of a raw CSV file named '{file_name}'.
    
    Your task is to infer the target BigQuery schema and identify the key columns needed for our data cleaning pipeline.
    
    RULES:
    1. Identify the logical `table_name` based on the file name or data content.
    2. Identify the primary key column (`id_column`). If the data lacks a unique ID, output exactly 'generate_uuid'.
    3. Identify the main date/time column (`date_column`). 
    4. Identify all monetary or metric columns (`numeric_cols`).
    5. Provide the exact BigQuery data type for EVERY column. Use NUMERIC for currency/money.
    
    DATA SAMPLE:
    {data_sample}
    """

    try:
        config: TableConfiguration = instructor_client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model="gemini-2.5-flash",
            response_model=TableConfiguration,
        )
        
        return config.model_dump_json(indent=4)
        
    except Exception as e:
        raise Exception(f"AI Schema Generation Failed: {e}")