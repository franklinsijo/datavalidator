# External Schema File Support

The Teradata to BigQuery Data Validator now supports reading schema definitions directly from database metadata exports, eliminating the need to manually define column mappings.

## Schema File Sources

### Teradata (DBC.columns)
Export schema information from Teradata's Data Dictionary using:

```sql
SELECT 
    DatabaseName,
    TableName, 
    ColumnName,
    ColumnType,
    ColumnLength,
    Nullable,
    ColumnId,
    ColumnFormat,
    DefaultValue,
    ColumnTitle
FROM DBC.columns 
WHERE DatabaseName = 'your_database' 
  AND TableName = 'your_table'
ORDER BY ColumnId;
```

**Required columns in export:**
- `DatabaseName` - Database name
- `TableName` - Table name  
- `ColumnName` - Column name
- `ColumnType` - Data type (INTEGER, VARCHAR, DECIMAL, etc.)
- `ColumnLength` - Column length (optional)
- `Nullable` - Y/N nullable flag (optional)

### BigQuery (INFORMATION_SCHEMA)
Export schema information from BigQuery's Information Schema using:

```sql
SELECT 
    table_catalog,
    table_schema, 
    table_name,
    column_name,
    ordinal_position,
    is_nullable,
    data_type,
    column_default
FROM `project.dataset.INFORMATION_SCHEMA.COLUMNS`
WHERE table_name = 'your_table'
ORDER BY ordinal_position;
```

**Required columns in export:**
- `table_catalog` - Project ID
- `table_schema` - Dataset name
- `table_name` - Table name
- `column_name` - Column name
- `data_type` - Data type (STRING, INT64, BOOL, etc.)
- `is_nullable` - YES/NO nullable flag (optional)

## Configuration Examples

### Basic External Schema
```yaml
tables:
  - table_name: 'customer_data'
    teradata_file: 'data/customers.csv'
    bigquery_file: 'data/customers.csv'
    
    schema:
      teradata_schema_file: 'schema/dbc_columns_customers.csv'
      bigquery_schema_file: 'schema/bq_schema_customers.csv'
```

### With Database/Dataset Filtering
```yaml
schema:
  teradata_schema_file: 'schema/dbc_columns_all_tables.csv'
  bigquery_schema_file: 'schema/bq_schema_all_tables.csv'
  teradata_database: 'PROD_DB'      # Filter by database
  bigquery_dataset: 'analytics'     # Filter by dataset
```

### Manual Column Mappings
When column names differ between systems:

```yaml
schema:
  teradata_schema_file: 'schema/dbc_columns.csv'
  bigquery_schema_file: 'schema/bq_schema.csv'
  
  column_mappings:
    'CUST_ID': 'customer_id'         # Teradata -> BigQuery
    'CUST_NAME': 'customer_name'
    'REG_DATE': 'registration_date'
    'ACTIVE_FLG': 'is_active'
```

### Column Overrides
Override automatically detected settings:

```yaml
schema:
  teradata_schema_file: 'schema/dbc_columns.csv'
  bigquery_schema_file: 'schema/bq_schema.csv'
  
  column_overrides:
    - name: 'internal_notes'         # Exclude from comparison
      compare: false
      
    - name: 'unit_price'            # Force specific type
      type: 'decimal'
      compare: true
```

### Mixed Configuration
Use external schemas with manual additions:

```yaml
schema:
  teradata_schema_file: 'schema/dbc_columns.csv'
  bigquery_schema_file: 'schema/bq_schema.csv'
  
  column_mappings:
    'LEGACY_COL': 'new_column_name'
  
  column_overrides:
    - name: 'audit_timestamp'       # Exclude audit columns
      compare: false
    - name: 'calculated_field'      # Override type detection
      type: 'decimal'
```

## Data Type Mapping

### Teradata to Standard Types
- `INTEGER, INT, BIGINT, SMALLINT` → `integer`
- `DECIMAL, NUMERIC, NUMBER, FLOAT, REAL, DOUBLE` → `decimal`  
- `DATE, TIMESTAMP` → `date`/`datetime`
- `BYTEINT` → `boolean` (assumed boolean usage)
- `VARCHAR, CHAR, CLOB` → `string`

### BigQuery to Standard Types
- `INT64, INTEGER, BIGINT` → `integer`
- `FLOAT64, NUMERIC, DECIMAL, BIGNUMERIC` → `decimal`
- `DATE` → `date`
- `DATETIME, TIMESTAMP, TIME` → `datetime`
- `BOOL, BOOLEAN` → `boolean`
- `STRING, TEXT, VARCHAR` → `string`

## Automatic Column Matching

The validator attempts to match columns using:

1. **Manual mappings** (highest priority)
2. **Exact name match** (case-insensitive)
3. **Common variations** (underscore/hyphen substitutions)

## Best Practices

### Schema File Preparation
1. **Export complete schemas** for all tables in a migration batch
2. **Use consistent naming** in exports (same column headers)
3. **Include metadata** like nullable flags and default values
4. **Filter appropriately** by database/dataset to avoid noise

### Configuration Management
1. **Separate schema files** by environment (dev/test/prod)
2. **Version control** schema files alongside configurations
3. **Test mappings** with sample data before full validation
4. **Document exceptions** in column_mappings and overrides

### Performance Optimization
1. **Filter schema exports** to relevant tables/databases only
2. **Use column_overrides** to exclude unnecessary columns
3. **Cache schema files** for repeated validations
4. **Validate schema files** exist before running validation

## Error Handling

### Common Issues
- **Missing schema files**: Validator checks file existence during configuration loading
- **Unmatched columns**: Warnings logged for columns that can't be mapped
- **Type conflicts**: Manual overrides can resolve automatic type detection issues
- **Empty schemas**: Error if no columns remain after filtering

### Troubleshooting
1. **Enable verbose logging** (`--verbose`) to see mapping details
2. **Check column counts** in logs to verify schema loading
3. **Review warnings** for unmapped columns
4. **Test with subset** of data first

## Migration Workflow

1. **Export schemas** from both Teradata and BigQuery
2. **Create base configuration** with schema file paths
3. **Run test validation** with sample data
4. **Add manual mappings** for unmatched columns
5. **Apply overrides** for special cases
6. **Validate full datasets** with final configuration
7. **Generate reports** for stakeholders

This approach significantly reduces manual configuration effort while providing flexibility for edge cases and system-specific requirements.