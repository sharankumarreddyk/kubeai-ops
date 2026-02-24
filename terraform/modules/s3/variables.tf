################################################################################
# S3 Module Variables
################################################################################

#------------------------------------------------------------------------------
# Bucket Naming
#------------------------------------------------------------------------------

variable "bucket_name" {
  description = "The name of the S3 bucket. If not provided, a name will be generated using bucket_prefix"
  type        = string
  default     = null
}

variable "bucket_prefix" {
  description = "Prefix for the bucket name when bucket_name is not provided"
  type        = string
  default     = "s3-bucket"
}

variable "environment" {
  description = "Environment name (e.g., dev, staging, prod)"
  type        = string
  default     = "dev"
}

variable "tags" {
  description = "A map of tags to add to all resources"
  type        = map(string)
  default     = {}
}

#------------------------------------------------------------------------------
# Bucket Settings
#------------------------------------------------------------------------------

variable "force_destroy" {
  description = "Allow destruction of non-empty bucket"
  type        = bool
  default     = false
}

variable "object_lock_enabled" {
  description = "Enable object lock (must be set at bucket creation)"
  type        = bool
  default     = false
}

#------------------------------------------------------------------------------
# Versioning
#------------------------------------------------------------------------------

variable "versioning_enabled" {
  description = "Enable versioning for the bucket"
  type        = bool
  default     = true
}

variable "mfa_delete_enabled" {
  description = "Enable MFA delete for versioned bucket"
  type        = bool
  default     = false
}

#------------------------------------------------------------------------------
# Server-Side Encryption
#------------------------------------------------------------------------------

variable "sse_algorithm" {
  description = "Server-side encryption algorithm (AES256 or aws:kms)"
  type        = string
  default     = "AES256"

  validation {
    condition     = contains(["AES256", "aws:kms"], var.sse_algorithm)
    error_message = "SSE algorithm must be either AES256 or aws:kms."
  }
}

variable "kms_key_id" {
  description = "KMS key ID for SSE-KMS encryption"
  type        = string
  default     = null
}

variable "bucket_key_enabled" {
  description = "Enable bucket key for SSE-KMS to reduce KMS costs"
  type        = bool
  default     = true
}

#------------------------------------------------------------------------------
# Public Access Block
#------------------------------------------------------------------------------

variable "block_public_acls" {
  description = "Block public ACLs"
  type        = bool
  default     = true
}

variable "block_public_policy" {
  description = "Block public bucket policies"
  type        = bool
  default     = true
}

variable "ignore_public_acls" {
  description = "Ignore public ACLs"
  type        = bool
  default     = true
}

variable "restrict_public_buckets" {
  description = "Restrict public bucket policies"
  type        = bool
  default     = true
}

#------------------------------------------------------------------------------
# Bucket Policy
#------------------------------------------------------------------------------

variable "bucket_policy" {
  description = "Custom bucket policy JSON document"
  type        = string
  default     = null
}

variable "enforce_ssl" {
  description = "Enforce SSL/TLS for all bucket access (applies default secure policy if bucket_policy is null)"
  type        = bool
  default     = true
}

#------------------------------------------------------------------------------
# Lifecycle Rules
#------------------------------------------------------------------------------

variable "lifecycle_rules" {
  description = "List of lifecycle rules for the bucket"
  type = list(object({
    id      = string
    enabled = bool
    filter = optional(object({
      prefix = optional(string)
      tag = optional(object({
        key   = string
        value = string
      }))
      and = optional(object({
        prefix = optional(string)
        tags   = optional(map(string))
      }))
    }))
    transitions = optional(list(object({
      days          = optional(number)
      date          = optional(string)
      storage_class = string
    })))
    noncurrent_version_transitions = optional(list(object({
      noncurrent_days = number
      storage_class   = string
    })))
    expiration = optional(object({
      days                         = optional(number)
      date                         = optional(string)
      expired_object_delete_marker = optional(bool)
    }))
    noncurrent_version_expiration = optional(object({
      noncurrent_days = number
    }))
    abort_incomplete_multipart_upload_days = optional(number)
  }))
  default = []
}

#------------------------------------------------------------------------------
# CORS Configuration
#------------------------------------------------------------------------------

variable "cors_rules" {
  description = "List of CORS rules for the bucket"
  type = list(object({
    allowed_headers = optional(list(string))
    allowed_methods = list(string)
    allowed_origins = list(string)
    expose_headers  = optional(list(string))
    max_age_seconds = optional(number)
  }))
  default = []
}

#------------------------------------------------------------------------------
# Bucket Logging
#------------------------------------------------------------------------------

variable "logging_configuration" {
  description = "Logging configuration for the bucket"
  type = object({
    target_bucket = string
    target_prefix = string
  })
  default = null
}

#------------------------------------------------------------------------------
# Replication Configuration
#------------------------------------------------------------------------------

variable "replication_configuration" {
  description = "Replication configuration for the bucket"
  type = object({
    role_arn = string
    rules = list(object({
      id       = string
      status   = string
      priority = optional(number)
      filter = optional(object({
        prefix = optional(string)
        tag = optional(object({
          key   = string
          value = string
        }))
      }))
      destination = object({
        bucket             = string
        storage_class      = optional(string)
        account_id         = optional(string)
        replica_kms_key_id = optional(string)
      })
      source_selection_criteria = optional(object({
        sse_kms_encrypted_objects = optional(object({
          enabled = bool
        }))
      }))
      delete_marker_replication = optional(bool)
    }))
  })
  default = null
}

#------------------------------------------------------------------------------
# Object Lock Configuration
#------------------------------------------------------------------------------

variable "object_lock_configuration" {
  description = "Object lock configuration (requires object_lock_enabled = true)"
  type = object({
    mode  = string # GOVERNANCE or COMPLIANCE
    days  = optional(number)
    years = optional(number)
  })
  default = null

  validation {
    condition     = var.object_lock_configuration == null || contains(["GOVERNANCE", "COMPLIANCE"], try(var.object_lock_configuration.mode, ""))
    error_message = "Object lock mode must be either GOVERNANCE or COMPLIANCE."
  }
}

#------------------------------------------------------------------------------
# Ownership Controls
#------------------------------------------------------------------------------

variable "object_ownership" {
  description = "Object ownership setting (BucketOwnerPreferred, ObjectWriter, or BucketOwnerEnforced)"
  type        = string
  default     = "BucketOwnerEnforced"

  validation {
    condition     = contains(["BucketOwnerPreferred", "ObjectWriter", "BucketOwnerEnforced"], var.object_ownership)
    error_message = "Object ownership must be BucketOwnerPreferred, ObjectWriter, or BucketOwnerEnforced."
  }
}

#------------------------------------------------------------------------------
# Notifications
#------------------------------------------------------------------------------

variable "notification_configuration" {
  description = "Bucket notification configuration for Lambda, SQS, or SNS"
  type = object({
    lambda_functions = optional(list(object({
      lambda_function_arn = string
      events              = list(string)
      filter_prefix       = optional(string)
      filter_suffix       = optional(string)
    })))
    queues = optional(list(object({
      queue_arn     = string
      events        = list(string)
      filter_prefix = optional(string)
      filter_suffix = optional(string)
    })))
    topics = optional(list(object({
      topic_arn     = string
      events        = list(string)
      filter_prefix = optional(string)
      filter_suffix = optional(string)
    })))
  })
  default = {}
}

#------------------------------------------------------------------------------
# Intelligent Tiering
#------------------------------------------------------------------------------

variable "intelligent_tiering_configurations" {
  description = "Map of intelligent tiering configurations"
  type = map(object({
    status = string
    filter = optional(object({
      prefix = optional(string)
      tags   = optional(map(string))
    }))
    tierings = list(object({
      access_tier = string
      days        = number
    }))
  }))
  default = {}
}
