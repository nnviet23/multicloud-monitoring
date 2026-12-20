package after_resolution

import rego.v1

# Rule 1: Moi custom attribute trong nhom multicloud phai co prefix "multicloud."
deny contains finding if {
    group := input.groups[_]
    group.id == "registry.multicloud.custom_attributes"
    attr := group.attributes[_]
    not startswith(attr.name, "multicloud.")
    finding := {
        "id": "multicloud_prefix_required",
        "level": "violation",
        "message": sprintf("Custom attribute '%s' phai bat dau bang prefix 'multicloud.' de tranh xung dot voi OTel SemConv.", [attr.name]),
    }
}

# Rule 2: Cam gan attribute thoi gian dong (received_time) vao datapoint cua metric
deny contains finding if {
    group := input.groups[_]
    group.type == "metric"
    attr := group.attributes[_]
    attr.name == "multicloud.hub.received_time"
    finding := {
        "id": "no_high_cardinality_timestamp_on_metric",
        "level": "violation",
        "signal_type": "metric",
        "signal_name": group.metric_name,
        "message": sprintf("Metric '%s' khong duoc chua attribute '%s' de tranh no high-cardinality tren Prometheus.", [group.metric_name, attr.name]),
    }
}