resource "google_storage_bucket" "bench" {
  name                        = "${var.project}-${local.name}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = local.labels
  lifecycle_rule {
    condition {
      age = 14
    }
    action {
      type = "Delete"
    }
  }
}

resource "google_service_account" "load" {
  account_id   = "${local.name}-load"
  display_name = "heimdall benchmark ${var.run_id}: the load VM"
}

resource "google_service_account" "node" {
  account_id   = "${local.name}-node"
  display_name = "heimdall benchmark ${var.run_id}: the app and redis VMs"
}

resource "google_storage_bucket_iam_member" "load_writes_the_bucket" {
  bucket = google_storage_bucket.bench.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.load.email}"
}

resource "google_storage_bucket_iam_member" "nodes_read_the_bucket" {
  bucket = google_storage_bucket.bench.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.node.email}"
}

resource "google_project_iam_custom_role" "failover" {
  count       = var.memorystore || var.memorystore_tls ? 1 : 0
  role_id     = "heimdallBenchFailover${replace(var.run_id, "-", "")}"
  title       = "heimdall benchmark ${var.run_id}: Memorystore failover"
  description = "Only what the load VM needs to trigger a Memorystore failover and wait for it."
  permissions = ["redis.instances.failover", "redis.instances.get", "redis.operations.get"]
}

resource "google_project_iam_member" "load_can_fail_over" {
  count   = var.memorystore || var.memorystore_tls ? 1 : 0
  project = var.project
  role    = google_project_iam_custom_role.failover[0].id
  member  = "serviceAccount:${google_service_account.load.email}"
}
