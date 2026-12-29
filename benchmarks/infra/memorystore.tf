resource "google_redis_instance" "plain" {
  count                   = var.memorystore ? 1 : 0
  name                    = "${local.name}-plain"
  tier                    = "STANDARD_HA"
  memory_size_gb          = 1
  redis_version           = "REDIS_7_2"
  region                  = var.region
  location_id             = var.zone
  authorized_network      = google_compute_network.bench.id
  connect_mode            = "DIRECT_PEERING"
  transit_encryption_mode = "DISABLED"
  labels                  = local.labels
}

resource "google_redis_instance" "tls" {
  count                   = var.memorystore_tls ? 1 : 0
  name                    = "${local.name}-tls"
  tier                    = "STANDARD_HA"
  memory_size_gb          = 1
  redis_version           = "REDIS_7_2"
  region                  = var.region
  location_id             = var.zone
  authorized_network      = google_compute_network.bench.id
  connect_mode            = "DIRECT_PEERING"
  transit_encryption_mode = "SERVER_AUTHENTICATION"
  labels                  = local.labels
}

locals {
  memorystore_ca_path = "/etc/heimdall-bench/memorystore-ca.pem"
  storages = merge(
    { redis = "redis://${local.ips.redis}:6379/0" },
    var.memorystore ? { memorystore = "redis://${google_redis_instance.plain[0].host}:${google_redis_instance.plain[0].port}/0" } : {},
    var.memorystore_tls ? { "memorystore-tls" = "rediss://${google_redis_instance.tls[0].host}:${google_redis_instance.tls[0].port}/0?ssl_ca_certs=${local.memorystore_ca_path}&ssl_cert_reqs=required" } : {},
  )
  memorystore_instances = merge(
    var.memorystore ? { memorystore = google_redis_instance.plain[0].id } : {},
    var.memorystore_tls ? { "memorystore-tls" = google_redis_instance.tls[0].id } : {},
  )
  memorystore_ca = var.memorystore_tls ? join("\n", [for cert in google_redis_instance.tls[0].server_ca_certs : cert.cert]) : ""
}
