locals {
  name = "hb-${var.run_id}"
  ips = {
    app   = "10.42.0.10"
    redis = "10.42.0.11"
    load  = "10.42.0.12"
  }
  labels = {
    heimdall-bench = var.run_id
  }
}

resource "google_compute_network" "bench" {
  name                    = local.name
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "bench" {
  name          = local.name
  network       = google_compute_network.bench.id
  region        = var.region
  ip_cidr_range = "10.42.0.0/24"
}

resource "google_compute_router" "bench" {
  name    = local.name
  network = google_compute_network.bench.id
  region  = var.region
}

resource "google_compute_router_nat" "bench" {
  name                               = local.name
  router                             = google_compute_router.bench.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
  min_ports_per_vm                   = 4096
}

resource "google_compute_firewall" "load_to_app" {
  name          = "${local.name}-load-to-app"
  network       = google_compute_network.bench.id
  direction     = "INGRESS"
  source_ranges = ["${local.ips.load}/32"]
  target_tags   = ["${local.name}-app"]
  allow {
    protocol = "tcp"
    ports    = ["8000", "9000"]
  }
}

resource "google_compute_firewall" "to_redis" {
  name          = "${local.name}-to-redis"
  network       = google_compute_network.bench.id
  direction     = "INGRESS"
  source_ranges = ["${local.ips.app}/32", "${local.ips.load}/32"]
  target_tags   = ["${local.name}-redis"]
  allow {
    protocol = "tcp"
    ports    = ["6379"]
  }
}

resource "google_compute_firewall" "load_to_redis_control" {
  name          = "${local.name}-load-to-redis-control"
  network       = google_compute_network.bench.id
  direction     = "INGRESS"
  source_ranges = ["${local.ips.load}/32"]
  target_tags   = ["${local.name}-redis"]
  allow {
    protocol = "tcp"
    ports    = ["9000"]
  }
}
