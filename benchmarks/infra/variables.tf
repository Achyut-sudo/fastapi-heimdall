variable "project" {
  type        = string
  description = "The Google Cloud project to run the benchmark in."
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "zone" {
  type    = string
  default = "us-central1-a"
}

variable "run_id" {
  type        = string
  description = "A short lowercase id for this run, used in every resource name."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,15}$", var.run_id))
    error_message = "run_id must be 3-16 lowercase letters, digits or hyphens, starting with a letter."
  }
}

variable "machine_type" {
  type    = string
  default = "c3-standard-4"
}

variable "image" {
  type    = string
  default = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
}

variable "max_run_hours" {
  type        = number
  description = "Every VM deletes itself after this many hours, whatever happens to the laptop."
  validation {
    condition     = var.max_run_hours >= 1 && var.max_run_hours <= 48
    error_message = "max_run_hours must be between 1 and 48."
  }
}

variable "source_kind" {
  type        = string
  description = "local: the code is in the bucket as code.tar.gz; github: the VMs clone source_commit."
  validation {
    condition     = contains(["local", "github"], var.source_kind)
    error_message = "source_kind must be local or github."
  }
}

variable "source_commit" {
  type        = string
  description = "The commit the code comes from (recorded, and cloned with source_kind github)."
}

variable "source_dirty" {
  type        = bool
  description = "Whether the code had uncommitted changes (local source only)."
}

variable "orchestrator_args" {
  type        = string
  description = "The selection options passed to the orchestrator, for example --groups cost --profile half."
}

variable "memorystore" {
  type        = bool
  description = "Create the Memorystore instance without TLS."
}

variable "memorystore_tls" {
  type        = bool
  description = "Create the Memorystore instance with TLS."
}
