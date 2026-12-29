output "bucket" {
  value = google_storage_bucket.bench.name
}

output "vms" {
  value = { for role, vm in google_compute_instance.bench : role => vm.name }
}

output "storages" {
  value = keys(local.storages)
}
