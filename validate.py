#!/usr/bin/env python3

"""

Data Validator for Teradata to BigQuery Migration

This script compares data between two flat files (CSV/TSV) exported from 
Teradata and BigQuery databases during migration. It validates data consistency
and generates detailed reports of any discrepancies found.

Features:
- Supports CSV and TSV file formats
- Handles large files efficiently using chunked processing
- Type-aware comparisons with custom handlers for data type mismatches
- External schema support from DBC.columns (Teradata) and INFORMATION_SCHEMA (BigQuery)
- Configurable via YAML for multiple table validations
- Cross-platform compatibility (Windows/Linux)
- Detailed reporting with row-level mismatch information
- Summary statistics and exportable reports

Usage:
    python validate.py config.yaml
    
Configuration:
    The YAML config file should contain table validation definitions.
    See sample_config.yaml for format details.
"""

import os
import sys
import csv
import yaml
import json
import logging
import argparse
import platform
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional, Union
from collections import defaultdict, Counter

# Configure logging for detailed execution tracking
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('data_validator.log')
    ]
)
logger = logging.getLogger(__name__)

class DataTypeHandler:
    """
    Handles data type conversions and comparisons between Teradata and BigQuery.
    
    Provides methods to normalize different data representations and handle
    common type mismatches that occur during database migrations.
    """
    
    @staticmethod
    def normalize_string(value: Any) -> str:
        """Convert any value to a normalized string for comparison."""
        if value is None or value == '':
            return ''
        return str(value).strip()
    
    @staticmethod
    def normalize_numeric(value: Any) -> Optional[Decimal]:
        """
        Convert numeric values to Decimal for precise comparison.
        
        Args:
            value: Input value to normalize
            
        Returns:
            Decimal representation or None if conversion fails
        """
        if value is None or value == '':
            return None
            
        # Handle string representations
        if isinstance(value, str):
            value = value.strip()
            if value == '' or value.upper() in ['NULL', 'NONE']:
                return None
                
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            logger.warning(f"Failed to convert '{value}' to numeric")
            return None
    
    @staticmethod
    def normalize_date(value: Any) -> Optional[str]:
        """
        Normalize date values to ISO format (YYYY-MM-DD).
        
        Handles common date formats from different database systems.
        
        Args:
            value: Date value in various formats
            
        Returns:
            ISO formatted date string or None if parsing fails
        """
        if value is None or value == '':
            return None
            
        value_str = str(value).strip()
        if value_str == '' or value_str.upper() in ['NULL', 'NONE']:
            return None
            
        # Common date formats to try
        date_formats = [
            '%Y-%m-%d',      # ISO format
            '%m/%d/%Y',      # US format
            '%d/%m/%Y',      # European format
            '%Y-%m-%d %H:%M:%S',  # With time
            '%m/%d/%Y %H:%M:%S',  # US with time
        ]
        
        for fmt in date_formats:
            try:
                parsed_date = datetime.strptime(value_str, fmt).date()
                return parsed_date.isoformat()
            except ValueError:
                continue
                
        logger.warning(f"Failed to parse date '{value}'")
        return None
    
    @staticmethod
    def normalize_boolean(value: Any) -> Optional[bool]:
        """
        Normalize boolean values from different representations.
        
        Args:
            value: Boolean value in various formats
            
        Returns:
            Boolean value or None if conversion fails
        """
        if value is None or value == '':
            return None
            
        value_str = str(value).strip().lower()
        if value_str == '' or value_str in ['null', 'none']:
            return None
            
        # True values
        if value_str in ['true', '1', 'yes', 'y', 't']:
            return True
        # False values
        elif value_str in ['false', '0', 'no', 'n', 'f']:
            return False
        else:
            logger.warning(f"Failed to convert '{value}' to boolean")
            return None

class SchemaFileReader:
    """
    Reads schema definitions from DBC.columns (Teradata) and INFORMATION_SCHEMA (BigQuery) exports.
    
    Supports parsing schema files exported from database metadata tables to automatically
    generate column mappings and data type information for validation.
    """
    
    @staticmethod
    def read_teradata_schema(file_path: str, table_name: str = None, database_name: str = None) -> Dict[str, Any]:
        """
        Read Teradata schema from DBC.columns export.
        
        Expected columns in DBC.columns export:
        - DatabaseName, TableName, ColumnName, ColumnType, ColumnLength, etc.
        
        Args:
            file_path: Path to DBC.columns export file
            table_name: Filter for specific table (optional)
            database_name: Filter for specific database (optional)
            
        Returns:
            Dictionary containing parsed schema information
        """
        schema_data = {'columns': []}
        
        try:
            with open(file_path, 'r', encoding='utf-8', newline='') as file:
                reader = csv.DictReader(file)
                
                # Normalize header names to handle different export formats
                headers = [h.strip().lower().replace(' ', '_') for h in reader.fieldnames]
                
                for row in reader:
                    # Normalize row keys
                    normalized_row = {k.strip().lower().replace(' ', '_'): v for k, v in row.items()}
                    
                    # Filter by table and database if specified
                    if table_name and normalized_row.get('tablename', '').lower() != table_name.lower():
                        continue
                    if database_name and normalized_row.get('databasename', '').lower() != database_name.lower():
                        continue
                    
                    # Extract column information
                    column_name = normalized_row.get('columnname', '')
                    column_type = normalized_row.get('columntype', '').upper()
                    
                    if column_name:
                        # Map Teradata data types to standard types
                        standard_type = SchemaFileReader._map_teradata_type(column_type)
                        
                        column_info = {
                            'name': column_name.lower(),
                            'teradata_name': column_name,
                            'type': standard_type,
                            'teradata_type': column_type,
                            'compare': True
                        }
                        
                        # Add additional metadata if available
                        if 'columnlength' in normalized_row:
                            column_info['length'] = normalized_row['columnlength']
                        if 'nullable' in normalized_row:
                            column_info['nullable'] = normalized_row['nullable'].upper() in ['Y', 'YES', 'TRUE']
                        
                        schema_data['columns'].append(column_info)
                        
            logger.info(f"Loaded {len(schema_data['columns'])} columns from Teradata schema file")
            return schema_data
            
        except Exception as e:
            raise Exception(f"Failed to read Teradata schema from {file_path}: {e}")
    
    @staticmethod
    def read_bigquery_schema(file_path: str, table_name: str = None, dataset_name: str = None) -> Dict[str, Any]:
        """
        Read BigQuery schema from INFORMATION_SCHEMA export.
        
        Expected columns in INFORMATION_SCHEMA.COLUMNS export:
        - table_catalog, table_schema, table_name, column_name, data_type, etc.
        
        Args:
            file_path: Path to INFORMATION_SCHEMA export file
            table_name: Filter for specific table (optional)
            dataset_name: Filter for specific dataset (optional)
            
        Returns:
            Dictionary containing parsed schema information
        """
        schema_data = {'columns': []}
        
        try:
            with open(file_path, 'r', encoding='utf-8', newline='') as file:
                reader = csv.DictReader(file)
                
                for row in reader:
                    # Normalize row keys
                    normalized_row = {k.strip().lower(): v for k, v in row.items()}
                    
                    # Filter by table and dataset if specified
                    if table_name and normalized_row.get('table_name', '').lower() != table_name.lower():
                        continue
                    if dataset_name and normalized_row.get('table_schema', '').lower() != dataset_name.lower():
                        continue
                    
                    # Extract column information
                    column_name = normalized_row.get('column_name', '')
                    data_type = normalized_row.get('data_type', '').upper()
                    
                    if column_name:
                        # Map BigQuery data types to standard types
                        standard_type = SchemaFileReader._map_bigquery_type(data_type)
                        
                        column_info = {
                            'name': column_name.lower(),
                            'bigquery_name': column_name,
                            'type': standard_type,
                            'bigquery_type': data_type,
                            'compare': True
                        }
                        
                        # Add additional metadata if available
                        if 'is_nullable' in normalized_row:
                            column_info['nullable'] = normalized_row['is_nullable'].upper() == 'YES'
                        if 'column_default' in normalized_row:
                            column_info['default_value'] = normalized_row['column_default']
                        
                        schema_data['columns'].append(column_info)
                        
            logger.info(f"Loaded {len(schema_data['columns'])} columns from BigQuery schema file")
            return schema_data
            
        except Exception as e:
            raise Exception(f"Failed to read BigQuery schema from {file_path}: {e}")
    
    @staticmethod
    def _map_teradata_type(teradata_type: str) -> str:
        """
        Map Teradata data types to standard validation types.
        
        Args:
            teradata_type: Teradata column type
            
        Returns:
            Standard type for validation
        """
        teradata_type = teradata_type.upper().strip()
        
        # Boolean types first (Teradata doesn't have native boolean, but might use BYTEINT)
        # Check this before integer types since BYTEINT is often used for booleans
        if 'BYTEINT' in teradata_type:
            return 'boolean'
        
        # Integer types
        if any(t in teradata_type for t in ['INTEGER', 'INT', 'BIGINT', 'SMALLINT']):
            return 'integer'
        
        # Decimal/Numeric types
        if any(t in teradata_type for t in ['DECIMAL', 'NUMERIC', 'NUMBER', 'FLOAT', 'REAL', 'DOUBLE']):
            return 'decimal'
        
        # Date/Time types
        if any(t in teradata_type for t in ['DATE', 'TIME', 'TIMESTAMP']):
            if 'TIME' in teradata_type and 'DATE' not in teradata_type:
                return 'datetime'
            return 'date' if 'DATE' in teradata_type else 'datetime'
        
        # String types (default)
        return 'string'
    
    @staticmethod
    def _map_bigquery_type(bigquery_type: str) -> str:
        """
        Map BigQuery data types to standard validation types.
        
        Args:
            bigquery_type: BigQuery column type
            
        Returns:
            Standard type for validation
        """
        bigquery_type = bigquery_type.upper().strip()
        
        # Integer types
        if bigquery_type in ['INT64', 'INTEGER', 'BIGINT', 'SMALLINT', 'TINYINT']:
            return 'integer'
        
        # Decimal/Numeric types
        if bigquery_type in ['FLOAT64', 'FLOAT', 'NUMERIC', 'DECIMAL', 'BIGNUMERIC']:
            return 'decimal'
        
        # Date/Time types
        if bigquery_type in ['DATE']:
            return 'date'
        if bigquery_type in ['DATETIME', 'TIMESTAMP', 'TIME']:
            return 'datetime'
        
        # Boolean types
        if bigquery_type in ['BOOL', 'BOOLEAN']:
            return 'boolean'
        
        # String types
        if bigquery_type in ['STRING', 'TEXT', 'VARCHAR', 'CHAR']:
            return 'string'
        
        # Default to string for unknown types
        return 'string'
    
    @staticmethod
    def merge_schemas(teradata_schema: Dict[str, Any], bigquery_schema: Dict[str, Any], 
                     column_mappings: Dict[str, str] = None) -> Dict[str, Any]:
        """
        Merge Teradata and BigQuery schemas into a unified schema for validation.
        
        Args:
            teradata_schema: Schema from DBC.columns
            bigquery_schema: Schema from INFORMATION_SCHEMA
            column_mappings: Optional manual column name mappings
            
        Returns:
            Merged schema suitable for DataValidator
        """
        merged_schema = {'columns': []}
        column_mappings = column_mappings or {}
        
        # Create lookup dictionaries
        td_columns = {col['teradata_name'].lower(): col for col in teradata_schema['columns']}
        bq_columns = {col['bigquery_name'].lower(): col for col in bigquery_schema['columns']}
        
        # Find matching columns
        for td_col_name, td_col in td_columns.items():
            # Try to find matching BigQuery column
            bq_col = None
            
            # 1. Check manual mappings first (try both original case and lowercase)
            original_td_name = td_col['teradata_name']  # Original case from schema
            if original_td_name in column_mappings:
                mapped_name = column_mappings[original_td_name].lower()
                bq_col = bq_columns.get(mapped_name)
            elif td_col_name in column_mappings:  # Try lowercase key
                mapped_name = column_mappings[td_col_name].lower()
                bq_col = bq_columns.get(mapped_name)
            
            # 2. Try exact name match
            if not bq_col:
                bq_col = bq_columns.get(td_col_name)
            
            # 3. Try common name variations
            if not bq_col:
                # Try underscore variations
                variations = [
                    td_col_name.replace('_', ''),
                    td_col_name.replace('_', '-'),
                    td_col_name.lower()
                ]
                for variation in variations:
                    if variation in bq_columns:
                        bq_col = bq_columns[variation]
                        break
            
            if bq_col:
                # Create merged column definition
                merged_col = {
                    'name': td_col['name'],
                    'teradata_name': td_col['teradata_name'],
                    'bigquery_name': bq_col['bigquery_name'],
                    'type': td_col['type'],  # Use Teradata type as primary
                    'teradata_type': td_col.get('teradata_type'),
                    'bigquery_type': bq_col.get('bigquery_type'),
                    'compare': True
                }
                
                # Add metadata if available
                if 'nullable' in td_col or 'nullable' in bq_col:
                    merged_col['nullable'] = td_col.get('nullable', bq_col.get('nullable'))
                
                merged_schema['columns'].append(merged_col)
                logger.debug(f"Mapped column: {td_col['teradata_name']} -> {bq_col['bigquery_name']}")
            else:
                logger.warning(f"No matching BigQuery column found for Teradata column: {td_col['teradata_name']}")
        
        logger.info(f"Merged schema contains {len(merged_schema['columns'])} matched columns")
        return merged_schema


class FileReader:
    
    def __init__(self, file_path: str, file_type: str, has_header: bool = True, 
                 chunk_size: int = 10000, encoding: str = 'utf-8'):
        """
        Initialize the file reader.
        
        Args:
            file_path: Path to the data file
            file_type: 'csv' or 'tsv'
            has_header: Whether the file contains a header row
            chunk_size: Number of rows to read in each chunk
            encoding: File encoding (default: utf-8)
        """
        self.file_path = Path(file_path)
        self.file_type = file_type.lower()
        self.has_header = has_header
        self.chunk_size = chunk_size
        self.encoding = encoding
        self.delimiter = ',' if file_type.lower() == 'csv' else '\t'
        
        # Validate file exists
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
            
    def get_headers(self) -> List[str]:
        """
        Extract column headers from the file.
        
        Returns:
            List of column names
        """
        try:
            with open(self.file_path, 'r', encoding=self.encoding, newline='') as file:
                reader = csv.reader(file, delimiter=self.delimiter)
                if self.has_header:
                    return next(reader)
                else:
                    # Generate generic column names if no header
                    first_row = next(reader)
                    return [f"col_{i+1}" for i in range(len(first_row))]
        except Exception as e:
            raise Exception(f"Failed to read headers from {self.file_path}: {e}")
    
    def read_chunks(self):
        """
        Generator that yields chunks of data rows.
        
        Yields:
            List of rows, where each row is a list of string values
        """
        try:
            with open(self.file_path, 'r', encoding=self.encoding, newline='') as file:
                reader = csv.reader(file, delimiter=self.delimiter)
                
                # Skip header if present
                if self.has_header:
                    next(reader)
                
                chunk = []
                for row_num, row in enumerate(reader, 1):
                    chunk.append(row)
                    
                    if len(chunk) >= self.chunk_size:
                        yield chunk
                        chunk = []
                
                # Yield remaining rows
                if chunk:
                    yield chunk
                    
        except Exception as e:
            raise Exception(f"Failed to read data from {self.file_path}: {e}")

class SchemaHandler:
    """
    Handles schema definitions and column mapping between source and target.
    
    Manages data type definitions and provides mapping between different
    column naming conventions used in Teradata and BigQuery.
    Supports both inline schema definitions and external schema files.
    """
    
    def __init__(self, schema_config: Dict[str, Any]):
        """
        Initialize schema handler with configuration.
        
        Args:
            schema_config: Dictionary containing schema definition or file paths
        """
        # Check if using external schema files
        if 'teradata_schema_file' in schema_config or 'bigquery_schema_file' in schema_config:
            self._load_from_schema_files(schema_config)
        else:
            # Use inline schema definition (backward compatibility)
            self.columns = schema_config.get('columns', [])
        
        # Build lookup structures
        self._build_lookup_maps()
    
    def _load_from_schema_files(self, schema_config: Dict[str, Any]):
        """
        Load schema from external DBC.columns and INFORMATION_SCHEMA files.
        
        Args:
            schema_config: Configuration containing schema file paths and options
        """
        teradata_schema = None
        bigquery_schema = None
        
        # Load Teradata schema if specified
        if 'teradata_schema_file' in schema_config:
            teradata_file = schema_config['teradata_schema_file']
            table_name = schema_config.get('table_name')
            database_name = schema_config.get('teradata_database')
            
            logger.info(f"Loading Teradata schema from: {teradata_file}")
            teradata_schema = SchemaFileReader.read_teradata_schema(
                teradata_file, table_name, database_name
            )
        
        # Load BigQuery schema if specified
        if 'bigquery_schema_file' in schema_config:
            bigquery_file = schema_config['bigquery_schema_file']
            table_name = schema_config.get('table_name')
            dataset_name = schema_config.get('bigquery_dataset')
            
            logger.info(f"Loading BigQuery schema from: {bigquery_file}")
            bigquery_schema = SchemaFileReader.read_bigquery_schema(
                bigquery_file, table_name, dataset_name
            )
        
        # Merge schemas if both are available
        if teradata_schema and bigquery_schema:
            column_mappings = schema_config.get('column_mappings', {})
            merged_schema = SchemaFileReader.merge_schemas(
                teradata_schema, bigquery_schema, column_mappings
            )
            self.columns = merged_schema['columns']
        elif teradata_schema:
            # Use Teradata schema only (assume BigQuery has same structure)
            self.columns = teradata_schema['columns']
            # Add BigQuery names if not present (assume same as Teradata)
            for col in self.columns:
                if 'bigquery_name' not in col:
                    col['bigquery_name'] = col['teradata_name'].lower()
        elif bigquery_schema:
            # Use BigQuery schema only (assume Teradata has same structure)
            self.columns = bigquery_schema['columns']
            # Add Teradata names if not present (assume uppercase BigQuery names)
            for col in self.columns:
                if 'teradata_name' not in col:
                    col['teradata_name'] = col['bigquery_name'].upper()
        else:
            raise ValueError("No schema information provided. Specify either inline schema or schema files.")
        
        # Apply column overrides if specified
        self._apply_column_overrides(schema_config)
    
    def _apply_column_overrides(self, schema_config: Dict[str, Any]):
        """
        Apply manual column overrides to the schema.
        
        Args:
            schema_config: Configuration that may contain column_overrides
        """
        column_overrides = schema_config.get('column_overrides', [])
        
        if not column_overrides:
            return
        
        # Create a map of overrides by column name
        override_map = {override['name']: override for override in column_overrides}
        
        # Apply overrides to existing columns
        for col in self.columns:
            col_name = col['name']
            if col_name in override_map:
                override = override_map[col_name]
                
                # Update column properties with override values
                for key, value in override.items():
                    if key != 'name':  # Don't override the name itself
                        col[key] = value
                
                logger.debug(f"Applied override for column '{col_name}': {override}")
    
    def _build_lookup_maps(self):
        """
        Build internal lookup maps for efficient column resolution.
        """
        self.column_map = {col['name']: col for col in self.columns}
        
        # Create mapping dictionaries for quick lookup
        self.teradata_to_common = {}
        self.bigquery_to_common = {}
        
        for col in self.columns:
            name = col['name']
            self.teradata_to_common[col.get('teradata_name', name)] = name
            self.bigquery_to_common[col.get('bigquery_name', name)] = name
    
    def get_column_type(self, column_name: str) -> str:
        """Get the data type for a given column."""
        return self.column_map.get(column_name, {}).get('type', 'string')
    
    def get_common_columns(self) -> List[str]:
        """Get list of common column names for comparison."""
        return [col['name'] for col in self.columns if col.get('compare', True)]
    
    def map_teradata_columns(self, teradata_headers: List[str]) -> Dict[str, str]:
        """Map Teradata column names to common names."""
        mapping = {}
        for header in teradata_headers:
            if header in self.teradata_to_common:
                mapping[header] = self.teradata_to_common[header]
        return mapping
    
    def map_bigquery_columns(self, bigquery_headers: List[str]) -> Dict[str, str]:
        """Map BigQuery column names to common names."""
        mapping = {}
        for header in bigquery_headers:
            if header in self.bigquery_to_common:
                mapping[header] = self.bigquery_to_common[header]
        return mapping

class DataValidator:
    """
    Main data validation engine that compares records between two data sources.
    
    Performs row-by-row comparison with type-aware validation and generates
    comprehensive reports of any discrepancies found.
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the data validator with configuration.
        
        Args:
            config: Configuration dictionary for a single table validation
        """
        self.config = config
        self.table_name = config['table_name']
        self.type_handler = DataTypeHandler()
        
        # Initialize file readers
        self.teradata_reader = FileReader(
            config['teradata_file'],
            config.get('teradata_file_type', 'csv'),
            config.get('has_header', True),
            config.get('chunk_size', 10000)
        )
        
        self.bigquery_reader = FileReader(
            config['bigquery_file'],
            config.get('bigquery_file_type', 'csv'),
            config.get('has_header', True),
            config.get('chunk_size', 10000)
        )
        
        # Initialize schema handler
        self.schema_handler = SchemaHandler(config['schema'])
        
        # Results tracking
        self.results = {
            'table_name': self.table_name,
            'total_rows': 0,
            'matched_rows': 0,
            'mismatched_rows': 0,
            'teradata_only_rows': 0,
            'bigquery_only_rows': 0,
            'column_mismatches': defaultdict(int),
            'mismatched_row_details': [],
            'validation_start': datetime.now(),
            'validation_end': None,
            'errors': []
        }
    
    def normalize_value(self, value: Any, data_type: str) -> Any:
        """
        Normalize a value based on its expected data type.
        
        Args:
            value: Raw value from the data file
            data_type: Expected data type
            
        Returns:
            Normalized value for comparison
        """
        if data_type.lower() in ['int', 'integer', 'bigint', 'smallint']:
            return self.type_handler.normalize_numeric(value)
        elif data_type.lower() in ['float', 'double', 'decimal', 'numeric']:
            return self.type_handler.normalize_numeric(value)
        elif data_type.lower() in ['date', 'datetime', 'timestamp']:
            return self.type_handler.normalize_date(value)
        elif data_type.lower() in ['bool', 'boolean']:
            return self.type_handler.normalize_boolean(value)
        else:
            # Default to string normalization
            return self.type_handler.normalize_string(value)
    
    def compare_rows(self, teradata_row: List[str], bigquery_row: List[str],
                    teradata_headers: List[str], bigquery_headers: List[str],
                    row_number: int) -> Dict[str, Any]:
        """
        Compare two rows and identify differences.
        
        Args:
            teradata_row: Row data from Teradata file
            bigquery_row: Row data from BigQuery file
            teradata_headers: Teradata column headers
            bigquery_headers: BigQuery column headers
            row_number: Current row number for reporting
            
        Returns:
            Dictionary containing comparison results
        """
        # Map columns to common names
        td_mapping = self.schema_handler.map_teradata_columns(teradata_headers)
        bq_mapping = self.schema_handler.map_bigquery_columns(bigquery_headers)
        
        # Create data dictionaries
        td_data = {}
        bq_data = {}
        
        # Map Teradata data
        for i, header in enumerate(teradata_headers):
            if i < len(teradata_row) and header in td_mapping:
                common_name = td_mapping[header]
                td_data[common_name] = teradata_row[i]
        
        # Map BigQuery data
        for i, header in enumerate(bigquery_headers):
            if i < len(bigquery_row) and header in bq_mapping:
                common_name = bq_mapping[header]
                bq_data[common_name] = bigquery_row[i]
        
        # Compare columns
        comparison_result = {
            'row_number': row_number,
            'is_match': True,
            'column_differences': {}
        }
        
        common_columns = self.schema_handler.get_common_columns()
        
        for column in common_columns:
            if column in td_data and column in bq_data:
                # Get column data type
                data_type = self.schema_handler.get_column_type(column)
                
                # Normalize values for comparison
                td_value = self.normalize_value(td_data[column], data_type)
                bq_value = self.normalize_value(bq_data[column], data_type)
                
                # Compare normalized values
                if td_value != bq_value:
                    comparison_result['is_match'] = False
                    comparison_result['column_differences'][column] = {
                        'teradata_value': td_data[column],
                        'bigquery_value': bq_data[column],
                        'normalized_teradata': str(td_value),
                        'normalized_bigquery': str(bq_value),
                        'data_type': data_type
                    }
                    
                    # Track column-level mismatches
                    self.results['column_mismatches'][column] += 1
            
            elif column in td_data and column not in bq_data:
                comparison_result['is_match'] = False
                comparison_result['column_differences'][column] = {
                    'teradata_value': td_data[column],
                    'bigquery_value': 'MISSING',
                    'error': 'Column missing in BigQuery data'
                }
                
            elif column not in td_data and column in bq_data:
                comparison_result['is_match'] = False
                comparison_result['column_differences'][column] = {
                    'teradata_value': 'MISSING',
                    'bigquery_value': bq_data[column],
                    'error': 'Column missing in Teradata data'
                }
        
        return comparison_result
    
    def validate(self) -> Dict[str, Any]:
        """
        Perform the complete data validation process.
        
        Returns:
            Dictionary containing validation results and statistics
        """
        logger.info(f"Starting validation for table: {self.table_name}")
        
        try:
            # Get headers from both files
            teradata_headers = self.teradata_reader.get_headers()
            bigquery_headers = self.bigquery_reader.get_headers()
            
            logger.info(f"Teradata columns: {len(teradata_headers)}")
            logger.info(f"BigQuery columns: {len(bigquery_headers)}")
            
            # Process data in chunks for memory efficiency
            row_number = 1
            
            # Read both files simultaneously
            teradata_chunks = self.teradata_reader.read_chunks()
            bigquery_chunks = self.bigquery_reader.read_chunks()
            
            try:
                while True:
                    # Get next chunks from both files
                    td_chunk = next(teradata_chunks, None)
                    bq_chunk = next(bigquery_chunks, None)
                    
                    # Check if both files have ended
                    if td_chunk is None and bq_chunk is None:
                        break
                    
                    # Handle case where files have different number of rows
                    if td_chunk is None:
                        self.results['bigquery_only_rows'] += len(bq_chunk) if bq_chunk else 0
                        break
                    
                    if bq_chunk is None:
                        self.results['teradata_only_rows'] += len(td_chunk) if td_chunk else 0
                        break
                    
                    # Compare rows in current chunks
                    max_rows = max(len(td_chunk), len(bq_chunk))
                    
                    for i in range(max_rows):
                        td_row = td_chunk[i] if i < len(td_chunk) else None
                        bq_row = bq_chunk[i] if i < len(bq_chunk) else None
                        
                        if td_row is not None and bq_row is not None:
                            # Compare both rows
                            comparison = self.compare_rows(
                                td_row, bq_row, teradata_headers, bigquery_headers, row_number
                            )
                            
                            if comparison['is_match']:
                                self.results['matched_rows'] += 1
                            else:
                                self.results['mismatched_rows'] += 1
                                # Store detailed mismatch info for first 100 mismatches
                                if len(self.results['mismatched_row_details']) < 100:
                                    self.results['mismatched_row_details'].append(comparison)
                        
                        elif td_row is not None:
                            self.results['teradata_only_rows'] += 1
                        
                        elif bq_row is not None:
                            self.results['bigquery_only_rows'] += 1
                        
                        row_number += 1
                        self.results['total_rows'] += 1
                    
                    # Log progress for large files
                    if row_number % 50000 == 0:
                        logger.info(f"Processed {row_number} rows...")
            
            except Exception as e:
                error_msg = f"Error during row comparison: {e}"
                logger.error(error_msg)
                self.results['errors'].append(error_msg)
            
            self.results['validation_end'] = datetime.now()
            duration = self.results['validation_end'] - self.results['validation_start']
            
            logger.info(f"Validation completed for {self.table_name}")
            logger.info(f"Total rows processed: {self.results['total_rows']}")
            logger.info(f"Matched rows: {self.results['matched_rows']}")
            logger.info(f"Mismatched rows: {self.results['mismatched_rows']}")
            logger.info(f"Duration: {duration}")
            
        except Exception as e:
            error_msg = f"Validation failed for table {self.table_name}: {e}"
            logger.error(error_msg)
            self.results['errors'].append(error_msg)
            self.results['validation_end'] = datetime.now()
        
        return self.results

class ReportGenerator:
    """
    Generates comprehensive reports of validation results.
    
    Creates both console output and file-based reports that can be
    shared with stakeholders and used for further analysis.
    """
    
    def __init__(self, output_dir: str = 'reports'):
        """
        Initialize the report generator.
        
        Args:
            output_dir: Directory to save report files
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def print_console_report(self, results: Dict[str, Any]):
        """
        Print a formatted report to the console.
        
        Args:
            results: Validation results dictionary
        """
        print(f"\n{'='*80}")
        print(f"VALIDATION REPORT: {results['table_name']}")
        print(f"{'='*80}")
        
        # Summary statistics
        total_rows = results['total_rows']
        matched_rows = results['matched_rows']
        mismatched_rows = results['mismatched_rows']
        td_only = results['teradata_only_rows']
        bq_only = results['bigquery_only_rows']
        
        print(f"\nSUMMARY STATISTICS:")
        print(f"  Total rows processed: {total_rows:,}")
        print(f"  Matched rows: {matched_rows:,} ({matched_rows/total_rows*100:.2f}%)" if total_rows > 0 else "  Matched rows: 0")
        print(f"  Mismatched rows: {mismatched_rows:,}")
        print(f"  Rows only in Teradata: {td_only:,}")
        print(f"  Rows only in BigQuery: {bq_only:,}")
        
        # Duration
        if results['validation_end'] and results['validation_start']:
            duration = results['validation_end'] - results['validation_start']
            print(f"  Validation duration: {duration}")
        
        # Column-level mismatches
        if results['column_mismatches']:
            print(f"\nCOLUMN MISMATCH DETAILS:")
            for column, count in sorted(results['column_mismatches'].items(), 
                                      key=lambda x: x[1], reverse=True):
                percentage = (count / total_rows * 100) if total_rows > 0 else 0
                print(f"  {column}: {count:,} mismatches ({percentage:.2f}%)")
        
        # Sample mismatched rows
        if results['mismatched_row_details']:
            print(f"\nSAMPLE MISMATCHED ROWS (first 5):")
            for i, detail in enumerate(results['mismatched_row_details'][:5]):
                print(f"  Row {detail['row_number']}:")
                for column, diff in detail['column_differences'].items():
                    print(f"    {column}: '{diff['teradata_value']}' vs '{diff['bigquery_value']}'")
                print()
        
        # Errors
        if results['errors']:
            print(f"\nERRORS ENCOUNTERED:")
            for error in results['errors']:
                print(f"  - {error}")
        
        print(f"{'='*80}\n")
    
    def generate_detailed_report(self, results: Dict[str, Any]) -> str:
        """
        Generate a detailed report file.
        
        Args:
            results: Validation results dictionary
            
        Returns:
            Path to the generated report file
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_filename = f"{results['table_name']}_validation_report_{timestamp}.json"
        report_path = self.output_dir / report_filename
        
        # Create a comprehensive report
        detailed_report = {
            'metadata': {
                'table_name': results['table_name'],
                'validation_timestamp': results['validation_start'].isoformat(),
                'validation_duration': str(results['validation_end'] - results['validation_start']) if results['validation_end'] else None,
                'generator': 'Teradata to BigQuery Data Validator',
                'version': '1.0'
            },
            'summary': {
                'total_rows': results['total_rows'],
                'matched_rows': results['matched_rows'],
                'mismatched_rows': results['mismatched_rows'],
                'teradata_only_rows': results['teradata_only_rows'],
                'bigquery_only_rows': results['bigquery_only_rows'],
                'match_percentage': (results['matched_rows'] / results['total_rows'] * 100) if results['total_rows'] > 0 else 0
            },
            'column_analysis': dict(results['column_mismatches']),
            'sample_mismatches': results['mismatched_row_details'][:50],  # First 50 mismatches
            'errors': results['errors'],
            'validation_status': 'SUCCESS' if not results['errors'] else 'COMPLETED_WITH_ERRORS'
        }
        
        # Write report to file
        try:
            with open(report_path, 'w', encoding='utf-8') as f:
                json.dump(detailed_report, f, indent=2, default=str)
            
            logger.info(f"Detailed report saved to: {report_path}")
            return str(report_path)
            
        except Exception as e:
            logger.error(f"Failed to save detailed report: {e}")
            return None
    
    def generate_summary_report(self, all_results: List[Dict[str, Any]]) -> str:
        """
        Generate a summary report for all validated tables.
        
        Args:
            all_results: List of validation results for all tables
            
        Returns:
            Path to the generated summary report file
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        summary_filename = f"validation_summary_report_{timestamp}.json"
        summary_path = self.output_dir / summary_filename
        
        # Calculate overall statistics
        total_tables = len(all_results)
        total_rows_all = sum(r['total_rows'] for r in all_results)
        total_matched_all = sum(r['matched_rows'] for r in all_results)
        total_mismatched_all = sum(r['mismatched_rows'] for r in all_results)
        
        # Create summary report
        summary_report = {
            'metadata': {
                'validation_timestamp': datetime.now().isoformat(),
                'total_tables_validated': total_tables,
                'generator': 'Teradata to BigQuery Data Validator',
                'version': '1.0'
            },
            'overall_summary': {
                'total_rows_across_all_tables': total_rows_all,
                'total_matched_rows': total_matched_all,
                'total_mismatched_rows': total_mismatched_all,
                'overall_match_percentage': (total_matched_all / total_rows_all * 100) if total_rows_all > 0 else 0
            },
            'table_summaries': [
                {
                    'table_name': r['table_name'],
                    'total_rows': r['total_rows'],
                    'matched_rows': r['matched_rows'],
                    'mismatched_rows': r['mismatched_rows'],
                    'match_percentage': (r['matched_rows'] / r['total_rows'] * 100) if r['total_rows'] > 0 else 0,
                    'has_errors': len(r['errors']) > 0,
                    'column_mismatch_count': len(r['column_mismatches'])
                }
                for r in all_results
            ],
            'recommendations': self._generate_recommendations(all_results)
        }
        
        # Write summary report to file
        try:
            with open(summary_path, 'w', encoding='utf-8') as f:
                json.dump(summary_report, f, indent=2, default=str)
            
            logger.info(f"Summary report saved to: {summary_path}")
            return str(summary_path)
            
        except Exception as e:
            logger.error(f"Failed to save summary report: {e}")
            return None
    
    def _generate_recommendations(self, all_results: List[Dict[str, Any]]) -> List[str]:
        """Generate recommendations based on validation results."""
        recommendations = []
        
        # Check for tables with high mismatch rates
        high_mismatch_tables = [
            r for r in all_results 
            if r['total_rows'] > 0 and (r['mismatched_rows'] / r['total_rows']) > 0.05
        ]
        
        if high_mismatch_tables:
            recommendations.append(
                f"Review {len(high_mismatch_tables)} tables with >5% mismatch rate for data quality issues"
            )
        
        # Check for common column issues
        all_column_mismatches = {}
        for result in all_results:
            for column, count in result['column_mismatches'].items():
                all_column_mismatches[column] = all_column_mismatches.get(column, 0) + count
        
        problematic_columns = [
            col for col, count in all_column_mismatches.items() 
            if count > 100
        ]
        
        if problematic_columns:
            recommendations.append(
                f"Investigate data type mappings for columns: {', '.join(problematic_columns[:5])}"
            )
        
        # Check for row count discrepancies
        row_discrepancy_tables = [
            r for r in all_results 
            if r['teradata_only_rows'] > 0 or r['bigquery_only_rows'] > 0
        ]
        
        if row_discrepancy_tables:
            recommendations.append(
                f"Review {len(row_discrepancy_tables)} tables with row count discrepancies"
            )
        
        return recommendations

def load_config(config_path: str) -> Dict[str, Any]:
    """
    Load and validate the YAML configuration file.
    
    Args:
        config_path: Path to the YAML configuration file
        
    Returns:
        Parsed configuration dictionary
        
    Raises:
        FileNotFoundError: If config file doesn't exist
        yaml.YAMLError: If config file has invalid YAML syntax
        ValueError: If config file has invalid structure
    """
    config_file = Path(config_path)
    
    if not config_file.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise yaml.YAMLError(f"Invalid YAML syntax in config file: {e}")
    
    # Validate configuration structure
    if not isinstance(config, dict):
        raise ValueError("Configuration must be a dictionary")
    
    if 'tables' not in config:
        raise ValueError("Configuration must contain 'tables' section")
    
    if not isinstance(config['tables'], list):
        raise ValueError("'tables' section must be a list")
    
    # Validate each table configuration
    required_fields = ['table_name', 'teradata_file', 'bigquery_file', 'schema']
    
    for i, table_config in enumerate(config['tables']):
        for field in required_fields:
            if field not in table_config:
                raise ValueError(f"Table {i+1}: Missing required field '{field}'")
        
        # Validate schema structure - support both inline and external schemas
        schema = table_config['schema']
        
        # Check if using external schema files
        has_external_schemas = ('teradata_schema_file' in schema or 
                              'bigquery_schema_file' in schema)
        
        if has_external_schemas:
            # Validate external schema file paths exist
            if 'teradata_schema_file' in schema:
                td_schema_path = Path(schema['teradata_schema_file'])
                if not td_schema_path.exists():
                    raise ValueError(f"Table {table_config['table_name']}: Teradata schema file not found: {schema['teradata_schema_file']}")
            
            if 'bigquery_schema_file' in schema:
                bq_schema_path = Path(schema['bigquery_schema_file'])
                if not bq_schema_path.exists():
                    raise ValueError(f"Table {table_config['table_name']}: BigQuery schema file not found: {schema['bigquery_schema_file']}")
            
        else:
            # Traditional inline schema validation
            if 'columns' not in schema:
                raise ValueError(f"Table {table_config['table_name']}: Schema must contain 'columns' or specify schema files")
            
            if not isinstance(schema['columns'], list):
                raise ValueError(f"Table {table_config['table_name']}: Schema columns must be a list")
            
            for col in schema['columns']:
                if 'name' not in col:
                    raise ValueError(f"Table {table_config['table_name']}: Column missing 'name' field")
    
    return config

def create_sample_config(output_path: str = 'sample_config.yaml'):
    """
    Create a sample configuration file to help users get started.
    
    Args:
        output_path: Path where the sample config will be created
    """
    sample_config = {
        'global_settings': {
            'chunk_size': 10000,
            'max_mismatches_to_report': 100,
            'output_directory': 'reports'
        },
        'tables': [
            {
                'table_name': 'customer_data',
                'teradata_file': 'data/teradata_customer_export.csv',
                'bigquery_file': 'data/bigquery_customer_export.csv',
                'teradata_file_type': 'csv',
                'bigquery_file_type': 'csv',
                'has_header': True,
                'chunk_size': 5000,
                'schema': {
                    'columns': [
                        {
                            'name': 'customer_id',
                            'type': 'integer',
                            'teradata_name': 'CUSTOMER_ID',
                            'bigquery_name': 'customer_id',
                            'compare': True
                        },
                        {
                            'name': 'customer_name',
                            'type': 'string',
                            'teradata_name': 'CUST_NAME',
                            'bigquery_name': 'customer_name',
                            'compare': True
                        },
                        {
                            'name': 'registration_date',
                            'type': 'date',
                            'teradata_name': 'REG_DATE',
                            'bigquery_name': 'registration_date',
                            'compare': True
                        },
                        {
                            'name': 'is_active',
                            'type': 'boolean',
                            'teradata_name': 'ACTIVE_FLG',
                            'bigquery_name': 'is_active',
                            'compare': True
                        }
                    ]
                }
            }
        ]
    }
    
    try:
        with open(output_path, 'w', encoding='utf-8') as f:
            yaml.dump(sample_config, f, default_flow_style=False, indent=2)
        
        print(f"Sample configuration created at: {output_path}")
        print("Please modify the sample configuration with your actual file paths and schema details.")
        
    except Exception as e:
        print(f"Failed to create sample configuration: {e}")

def main():
    """
    Main entry point for the data validator application.
    
    Handles command line arguments, loads configuration, and orchestrates
    the validation process for all configured tables.
    """
    parser = argparse.ArgumentParser(
        description='Validate data consistency between Teradata and BigQuery exports',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python validate.py config.yaml              # Run validation with config file
  python validate.py --sample-config          # Create sample configuration
  python validate.py config.yaml --output reports/  # Custom output directory
  
Configuration File Format:
  The configuration file should be in YAML format and contain table definitions
  with file paths, schema mappings, and validation settings. Use --sample-config
  to generate a template configuration file.
        """
    )
    
    parser.add_argument(
        'config_file',
        nargs='?',
        help='Path to the YAML configuration file'
    )
    
    parser.add_argument(
        '--sample-config',
        action='store_true',
        help='Create a sample configuration file and exit'
    )
    
    parser.add_argument(
        '--output',
        '-o',
        default='reports',
        help='Output directory for validation reports (default: reports)'
    )
    
    parser.add_argument(
        '--verbose',
        '-v',
        action='store_true',
        help='Enable verbose logging'
    )
    
    args = parser.parse_args()
    
    # Set logging level based on verbosity
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Handle sample config creation
    if args.sample_config:
        create_sample_config()
        return
    
    # Validate arguments
    if not args.config_file:
        print("Error: Configuration file is required")
        print("Use --sample-config to create a sample configuration file")
        parser.print_help()
        sys.exit(1)
    
    try:
        # Load configuration
        logger.info(f"Loading configuration from: {args.config_file}")
        config = load_config(args.config_file)
        
        # Initialize report generator
        report_generator = ReportGenerator(args.output)
        
        # Process each table
        all_results = []
        tables_to_process = config['tables']
        
        logger.info(f"Found {len(tables_to_process)} tables to validate")
        
        for i, table_config in enumerate(tables_to_process, 1):
            logger.info(f"Processing table {i}/{len(tables_to_process)}: {table_config['table_name']}")
            
            try:
                # Create validator instance
                validator = DataValidator(table_config)
                
                # Run validation
                results = validator.validate()
                all_results.append(results)
                
                # Generate console report
                report_generator.print_console_report(results)
                
                # Generate detailed report file
                report_path = report_generator.generate_detailed_report(results)
                if report_path:
                    logger.info(f"Detailed report saved: {report_path}")
                
            except Exception as e:
                error_msg = f"Failed to validate table {table_config['table_name']}: {e}"
                logger.error(error_msg)
                
                # Create a minimal error result
                error_result = {
                    'table_name': table_config['table_name'],
                    'total_rows': 0,
                    'matched_rows': 0,
                    'mismatched_rows': 0,
                    'teradata_only_rows': 0,
                    'bigquery_only_rows': 0,
                    'column_mismatches': {},
                    'mismatched_row_details': [],
                    'validation_start': datetime.now(),
                    'validation_end': datetime.now(),
                    'errors': [error_msg]
                }
                all_results.append(error_result)
        
        # Generate summary report
        if all_results:
            summary_path = report_generator.generate_summary_report(all_results)
            if summary_path:
                logger.info(f"Summary report saved: {summary_path}")
        
        # Print final summary
        print(f"\n{'='*80}")
        print("VALIDATION COMPLETE")
        print(f"{'='*80}")
        print(f"Tables processed: {len(all_results)}")
        print(f"Reports saved to: {args.output}")
        
        # Calculate overall success rate
        successful_tables = [r for r in all_results if not r['errors']]
        print(f"Successful validations: {len(successful_tables)}/{len(all_results)}")
        
        if len(successful_tables) < len(all_results):
            print("Note: Some validations encountered errors. Check the log file for details.")
        
        print(f"{'='*80}")
        
    except Exception as e:
        logger.error(f"Application failed: {e}")
        print(f"Error: {e}")
        sys.exit(1)

# Entry point for the script
if __name__ == '__main__':
    main()