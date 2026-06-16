# analytics_engine/deploy_views.py
import os
import json

def deploy():
    # 1. Setup Targets
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT", "strong-kit-475107-k1") # change to project
    dataset_id = os.environ.get("DATASET_ID", "fpaa_ai_dataset") # change to BQ dataset
    
    # Where the templates live, and where the final code should go
    template_dir = "templates"
    dataform_output_dir = "../dataform_workspace/definitions" # Adjust this to your real Dataform folder
    
    print("="*60)
    print(f"🚀 GENERATING DATAFORM FILES FOR: {dataset_id}")
    print("="*60)

    # 2. Load Mapping
    mapping_file = f"{dataset_id}_mapping.json"
    if not os.path.exists(mapping_file):
        print(f"❌ Error: Cannot find {mapping_file}")
        return

    with open(mapping_file, "r") as f:
        mapping_dict = json.load(f)
        
    mapping_dict['project_id'] = project_id
    mapping_dict['dataset_id'] = dataset_id

    # 3. Process All Templates Dynamically
    for root, dirs, files in os.walk(template_dir):
        for file in files:
            if file.endswith(".sqlx") or file.endswith(".js"):
                template_path = os.path.join(root, file)
                
                # Read the template
                with open(template_path, "r") as tf:
                    template_content = tf.read()
                
                try:
                    # Inject the JSON variables
                    final_sqlx = template_content.format(**mapping_dict)
                    
                    # Figure out where to save it (maintaining the views/ vs assertions/ structure)
                    relative_path = os.path.relpath(root, template_dir)
                    output_subdir = os.path.join(dataform_output_dir, relative_path)
                    os.makedirs(output_subdir, exist_ok=True)
                    
                    # Write the final file
                    output_path = os.path.join(output_subdir, file)
                    with open(output_path, "w") as of:
                        of.write(final_sqlx)
                        
                    print(f"✅ Generated: {output_path}")
                except KeyError as e:
                    print(f"❌ Failed to generate {file}: Missing key {e} in JSON mapping.")

    print("\n🎉 Generation Complete! Your Dataform workspace is ready.")

if __name__ == "__main__":
    deploy()