output "topic_id" { value = google_pubsub_topic.eventos.id }
output "topic_name" { value = google_pubsub_topic.eventos.name }
output "dlq_topic_name" { value = google_pubsub_topic.dlq.name }
output "subscription_name" { value = google_pubsub_subscription.push.name }
output "dlq_subscription_name" { value = google_pubsub_subscription.dlq_revision.name }
