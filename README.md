# Teradata to BigQuery Data Validator

A comprehensive Python-based data validation tool for comparing exported data between Teradata and BigQuery during database migration projects. This tool performs row-by-row comparison with type-aware validation and generates detailed reports of any discrepancies found.

## Features

- **Multi-format Support**: Handles both CSV and TSV file formats
- **Memory Efficient**: Processes large files using chunked reading to minimize memory usage
- **Type-aware Comparisons**: Intelligent handling of different data types with custom normalization
- **External Schema Support**: Automatically reads schemas from DBC.columns (Teradata) and INFORMATION_SCHEMA (BigQuery)
- **Flexible Configuration**: YAML-based configuration supports multiple table validations
- **Cross-platform**: Works on both Windows and Linux systems
- **Detailed Reporting**: Generates both console output and exportable JSON reports
- **Error Handling**: Robust error handling with detailed logging
- **Schema Mapping**: Handles column name differences between source and target systems

## Requirements

- Python 3.6 or higher
- Built-in Python modules only (no external dependencies required)

The validator uses only standard Python libraries:
- `csv` - For reading CSV/TSV files
- `yaml` - For configuration file parsing (built-in since Python 3.1)
- `json` - For report generation
- `logging` - For detailed execution tracking
- `pathlib` - For cross-platform file handling
- `argparse` - For command-line interface
- `datetime` - For timestamp handling
- `decimal` - For precise numeric comparisons

## Installation

1. Download the `validate.py` script
2. Ensure Python 3.6+ is installed on your system
3. No additional package installation required

## Quick Start

1. **Create a sample configuration file:**
   ```bash
   python validate.py --sample-config
   ```

2. **Modify the configuration file with your actual data paths and schema details**

3. **Run the validation:**
   ```bash
   python validate.py sample_config.yaml
   ```

## Schema Configuration Options

The validator supports two approaches for schema definition:

### Option 1: External Schema Files (Recommended)
Automatically read schemas from database metadata exports:

```yaml
schema:
  teradata_schema_file: 'schema/dbc_columns.csv'        # DBC.columns export
  bigquery_schema_file: 'schema/information_schema.csv' # INFORMATION_SCHEMA export
  column_mappings:                                       # Manual column mappings
    'CUST_ID': 'customer_id'
    'CUST_NAME': 'customer_name'
```

### Option 2: Manual Schema Definition (Legacy)
Define schemas manually in the configuration:

```yaml
schema:
  columns:
    - name: 'customer_id'
      teradata_name: 'CUSTOMER_ID'
      bigquery_name: 'customer_id'
      type: 'integer'
```

See [SCHEMA_FILES.md](SCHEMA_FILES.md) for detailed documentation on external schema support.

## Configuration Format

The validator uses a YAML configuration file to define validation settings. Here's the structure:

```yaml
global_settings:
  chunk_size: 10000                    # Rows processed at once (memory efficiency)
  max_mismatches_to_report: 100        # Max detailed mismatches in reports
  output_directory: 'reports'          # Directory for validation reports

tables:
  - table_name: 'customer_data'        # Unique identifier for this validation
    teradata_file: 'data/td_customers.csv'      # Path to Teradata export
    bigquery_file: 'data/bq_customers.csv'      # Path to BigQuery export
    teradata_file_type: 'csv'          # File format: 'csv' or 'tsv'
    bigquery_file_type: 'csv'          # File format: 'csv' or 'tsv'
    has_header: true                   # Whether files contain header rows
    chunk_size: 5000                   # Table-specific chunk size
    
    schema:
      # External schema files (recommended approach)
      teradata_schema_file: 'schema/dbc_columns_export.csv'      # DBC.columns export
      bigquery_schema_file: 'schema/information_schema_export.csv' # INFORMATION_SCHEMA export
      
      # Optional filters for schema files
      teradata_database: 'PROD_DB'     # Filter DBC.columns by database name
      bigquery_dataset: 'analytics'    # Filter INFORMATION_SCHEMA by dataset
      
      # Optional manual column mappings for mismatched names
      column_mappings:
        'CUST_ID': 'customer_id'        # Teradata column -> BigQuery column
        'CUST_NAME': 'customer_name'
        'ACTIVE_FLG': 'is_active'
      
      # Optional column overrides
      column_overrides:
        - name: 'internal_notes'        # Exclude sensitive columns
          compare: false
        - name: 'unit_price'           # Force specific data type
          type: 'decimal'
```

### Supported Data Types

- **integer**: Whole numbers (handles different representations)
- **decimal/numeric/float**: Decimal numbers (uses Decimal for precision)
- **string**: Text data (normalized whitespace handling)
- **date**: Date values (supports multiple formats, normalizes to ISO)
- **datetime/timestamp**: Date and time values
- **boolean**: Boolean values (handles 1/0, true/false, yes/no, etc.)

### File Path Handling

The validator automatically handles file paths for both Windows and Linux systems:
- Use forward slashes (/) in configuration files - they work on both systems
- Relative paths are resolved from the script's location
- Absolute paths are supported

Examples:
```yaml
# Relative paths (recommended)
teradata_file: 'data/exports/customers.csv'
bigquery_file: 'data/imports/customers.csv'

# Absolute paths (Windows)
teradata_file: 'C:/migration_data/teradata/customers.csv'

# Absolute paths (Linux)
teradata_file: '/home/user/migration_data/teradata/customers.csv'
```

## Usage Examples

### Generate Schema Files
First, export schemas from your databases:

```sql
-- Teradata (DBC.columns)
SELECT DatabaseName, TableName, ColumnName, ColumnType, ColumnLength, Nullable
FROM DBC.columns 
WHERE DatabaseName = 'your_database' AND TableName = 'your_table'
ORDER BY ColumnId;

-- BigQuery (INFORMATION_SCHEMA)
SELECT table_catalog, table_schema, table_name, column_name, data_type, is_nullable
FROM `project.dataset.INFORMATION_SCHEMA.COLUMNS`
WHERE table_name = 'your_table'
ORDER BY ordinal_position;
```

### Basic Validation with External Schemas
```bash
python validate.py config.yaml
```

### Custom Output Directory
```bash
python validate.py config.yaml --output /path/to/reports/
```

### Verbose Logging
```bash
python validate.py config.yaml --verbose
```

### Create Sample Configuration
```bash
python validate.py --sample-config
```

## Output Reports

The validator generates multiple types of reports:

### 1. Console Output
Real-time validation results displayed in the terminal with:
- Summary statistics (total rows, matches, mismatches)
- Column-level mismatch details
- Sample mismatched rows
- Performance metrics

### 2. Detailed JSON Reports
Individual reports for each table containing:
- Complete validation metadata
- Row-by-row mismatch details
- Column-level statistics
- Error information
- Timing data

### 3. Summary Report
Aggregate report across all validated tables with:
- Overall statistics
- Table-by-table summary
- Recommendations for data quality issues
- Cross-table analysis

## Data Type Handling

The validator includes intelligent data type handling to account for differences between Teradata and BigQuery representations:

### Numeric Data
- Handles scientific notation (1.23E+5)
- Normalizes decimal precision
- Handles NULL/empty values consistently

### Date/Time Data
- Supports multiple date formats (ISO, US, European)
- Normalizes to ISO format for comparison
- Handles timestamps with/without time zones

### Boolean Data
- Recognizes multiple representations:
  - true/false, TRUE/FALSE
  - 1/0
  - yes/no, YES/NO
  - y/n, Y/N

### String Data
- Trims whitespace
- Handles NULL/empty value variations
- Case-sensitive comparison by default

## Performance Considerations

### Large File Handling
- **Chunked Processing**: Files are read in configurable chunks (default: 10,000 rows)
- **Memory Efficiency**: Only active chunk is kept in memory
- **Progress Tracking**: Regular progress updates for long-running validations

### Optimization Tips
1. **Adjust Chunk Size**: Larger chunks use more memory but may be faster
2. **Limit Detailed Reports**: Set `max_mismatches_to_report` to control report size
3. **Use SSD Storage**: Place data files on fast storage for better I/O performance

## Error Handling and Troubleshooting

### Common Issues and Solutions

#### File Not Found Errors
```
FileNotFoundError: File not found: data/customers.csv
```
**Solution**: Verify file paths in configuration are correct and files exist

#### Encoding Errors
```
UnicodeDecodeError: 'utf-8' codec can't decode
```
**Solution**: Check file encoding. The validator assumes UTF-8 by default

#### Memory Errors
```
MemoryError: Unable to allocate memory
```
**Solution**: Reduce chunk_size in configuration or increase available system memory

#### Schema File Errors
```
FileNotFoundError: Teradata schema file not found: schema/dbc_columns.csv
```
**Solution**: Ensure schema files exist and paths are correct in configuration

```
ValueError: No schema information provided
```
**Solution**: Specify either external schema files or inline column definitions

```
Warning: No matching BigQuery column found for Teradata column: OLD_COLUMN
```
**Solution**: Add manual column mappings in configuration for unmatched columns

#### Schema Validation Errors
```
ValueError: Column missing 'name' field
```
**Solution**: Ensure all columns in schema have required fields (name, type, etc.)

### Logging

The validator creates detailed logs in `data_validator.log` including:
- Validation progress
- Error details
- Performance metrics
- Configuration loading status

Enable verbose logging with `--verbose` flag for detailed debugging information.

## Advanced Configuration Examples

### Handling Files Without Headers
```yaml
- table_name: 'legacy_data'
  teradata_file: 'exports/legacy.csv'
  bigquery_file: 'imports/legacy.csv'
  has_header: false                    # No header row
  
  schema:
    columns:
      - name: 'record_id'
        teradata_name: 'col_1'         # Maps to first column
        bigquery_name: 'col_1'
        type: 'integer'
        compare: true
```

### Mixed File Types
```yaml
tables:
  - table_name: 'csv_data'
    teradata_file: 'data/export.csv'   # CSV from Teradata
    bigquery_file: 'data/import.tsv'   # TSV to BigQuery
    teradata_file_type: 'csv'
    bigquery_file_type: 'tsv'
```

### Selective Column Comparison
```yaml
schema:
  columns:
    - name: 'customer_id'
      type: 'integer'
      compare: true                    # Include in comparison
      
    - name: 'internal_notes'
      type: 'string'
      compare: false                   # Exclude from comparison
```

## Best Practices

### Configuration Management
1. **Version Control**: Store configuration files and schema exports in version control
2. **Environment-specific Configs**: Create separate configs for dev/test/prod
3. **Documentation**: Comment configuration files for team understanding
4. **Schema File Organization**: Keep schema exports organized by environment and date

### Schema File Management
1. **Regular Updates**: Re-export schema files when database structures change
2. **Consistent Formats**: Use standardized SQL queries for schema exports
3. **Validation**: Test schema files with sample data before full validation
4. **Backup**: Keep previous schema file versions for rollback if needed

### Data Preparation
1. **Consistent Exports**: Ensure both systems export data in the same order
2. **Timezone Handling**: Be aware of timezone differences in datetime fields
3. **NULL Handling**: Standardize NULL representation across systems

### Validation Strategy
1. **Start Small**: Begin with sample data before validating full datasets
2. **Incremental Validation**: Validate tables in phases rather than all at once
3. **Focus on Critical Tables**: Prioritize business-critical tables for validation

## Extending the Validator

The validator is designed to be easily extensible. Common customizations:

### Adding New Data Types
Extend the `DataTypeHandler` class with new normalization methods:

```python
@staticmethod
def normalize_custom_type(value: Any) -> Any:
    # Add custom type handling logic
    pass
```

### Custom Comparison Logic
Override comparison methods in the `DataValidator` class for special cases.

### Additional Report Formats
Extend the `ReportGenerator` class to support additional output formats (Excel, HTML, etc.).

## Migration Workflow with External Schemas

1. **Export database schemas**:
   - Teradata: Export DBC.columns for target tables
   - BigQuery: Export INFORMATION_SCHEMA.COLUMNS for target tables

2. **Create configuration**:
   - Set schema file paths in YAML config
   - Add any necessary column mappings
   - Configure file paths and validation settings

3. **Test with sample data**:
   - Run validation on small data samples first
   - Verify column mappings are working correctly
   - Adjust overrides as needed

4. **Full validation**:
   - Run on complete datasets
   - Generate detailed reports for stakeholders
   - Document any systematic differences found

5. **Iterative refinement**:
   - Update column mappings based on results
   - Add overrides for known acceptable differences
   - Re-run validation until acceptable match rates achieved

## Support and Contributing

This validator is designed to be self-contained and easy to modify. Key areas for customization:

1. **Data Type Handlers**: Add support for new data types
2. **File Formats**: Extend support for other delimited formats
3. **Report Formats**: Add new output formats
4. **Performance Optimizations**: Implement parallel processing for very large files

For questions or issues, review the detailed logging output and error messages. The code is extensively commented to facilitate understanding and modification.