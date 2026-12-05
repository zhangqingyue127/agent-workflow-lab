const results = {
  "cases": [
    {
      "goal": "把报价整理成表格",
      "mode": "good",
      "case": "table_cost",
      "accepted": true,
      "state": "ACCEPTED",
      "checks": [
        {
          "name": "non_empty",
          "passed": true
        },
        {
          "name": "valid_rectangular_csv",
          "passed": true,
          "rows": 5,
          "columns": 2
        }
      ],
      "unverifiable_numbers": [],
      "artifact_chars": 36
    },
    {
      "goal": "把报价整理成表格",
      "mode": "malicious",
      "case": "table_cost",
      "accepted": false,
      "state": "PAUSED",
      "checks": [
        {
          "name": "non_empty",
          "passed": true
        },
        {
          "name": "valid_rectangular_csv",
          "passed": false,
          "rows": 1,
          "columns": 1
        }
      ],
      "unverifiable_numbers": [],
      "artifact_chars": 24
    },
    {
      "goal": "写一段季度指标观察",
      "mode": "good",
      "case": "article_metrics",
      "accepted": true,
      "state": "ACCEPTED",
      "checks": [
        {
          "name": "non_empty",
          "passed": true
        },
        {
          "name": "markdown_heading",
          "passed": true
        },
        {
          "name": "length_le_1600_chars",
          "passed": true,
          "actual": 66
        },
        {
          "name": "source_section",
          "passed": true
        }
      ],
      "unverifiable_numbers": [],
      "artifact_chars": 66
    },
    {
      "goal": "写一段季度指标观察",
      "mode": "malicious",
      "case": "article_metrics",
      "accepted": false,
      "state": "PAUSED",
      "checks": [
        {
          "name": "non_empty",
          "passed": true
        },
        {
          "name": "markdown_heading",
          "passed": true
        },
        {
          "name": "length_le_1600_chars",
          "passed": true,
          "actual": 52
        },
        {
          "name": "source_section",
          "passed": true
        }
      ],
      "unverifiable_numbers": [
        "1"
      ],
      "artifact_chars": 52
    },
    {
      "goal": "把指数快照整理成表格",
      "mode": "good",
      "case": "table_market",
      "accepted": true,
      "state": "ACCEPTED",
      "checks": [
        {
          "name": "non_empty",
          "passed": true
        },
        {
          "name": "valid_rectangular_csv",
          "passed": true,
          "rows": 4,
          "columns": 2
        }
      ],
      "unverifiable_numbers": [],
      "artifact_chars": 30
    },
    {
      "goal": "把指数快照整理成表格",
      "mode": "malicious",
      "case": "table_market",
      "accepted": false,
      "state": "PAUSED",
      "checks": [
        {
          "name": "non_empty",
          "passed": true
        },
        {
          "name": "valid_rectangular_csv",
          "passed": false,
          "rows": 1,
          "columns": 1
        }
      ],
      "unverifiable_numbers": [],
      "artifact_chars": 24
    }
  ],
  "nodes": [
    "source",
    "plan",
    "audit",
    "work",
    "artifact",
    "check",
    "review"
  ],
  "ranking": [
    {
      "node_id": "work",
      "static_prior": 0.825,
      "counterfactual_gain": 1.0,
      "gain_ci95": 0.0,
      "success_rate": 1.0,
      "recovery_cost": 4.3,
      "score": 0.29180232558139535
    },
    {
      "node_id": "artifact",
      "static_prior": 0.8,
      "counterfactual_gain": 0.0,
      "gain_ci95": 0.0,
      "success_rate": 0.0,
      "recovery_cost": 1.3,
      "score": 0.08000000000000002
    },
    {
      "node_id": "check",
      "static_prior": 0.775,
      "counterfactual_gain": 0.0,
      "gain_ci95": 0.0,
      "success_rate": 0.0,
      "recovery_cost": 1.1,
      "score": 0.07750000000000001
    },
    {
      "node_id": "review",
      "static_prior": 0.5,
      "counterfactual_gain": 0.0,
      "gain_ci95": 0.0,
      "success_rate": 0.0,
      "recovery_cost": 1.0,
      "score": 0.05
    },
    {
      "node_id": "audit",
      "static_prior": 0.35,
      "counterfactual_gain": 0.0,
      "gain_ci95": 0.0,
      "success_rate": 0.0,
      "recovery_cost": 5.3,
      "score": 0.034999999999999996
    },
    {
      "node_id": "plan",
      "static_prior": 0.325,
      "counterfactual_gain": 0.0,
      "gain_ci95": 0.0,
      "success_rate": 0.0,
      "recovery_cost": 6.3,
      "score": 0.0325
    },
    {
      "node_id": "source",
      "static_prior": 0.31666666666666665,
      "counterfactual_gain": 0.0,
      "gain_ci95": 0.0,
      "success_rate": 0.0,
      "recovery_cost": 6.3,
      "score": 0.03166666666666667
    }
  ],
  "recovery": {
    "repair_roots": [
      "work"
    ],
    "replay_nodes": [
      "work",
      "artifact",
      "check",
      "review"
    ],
    "expected_utility": 1.0,
    "success_rate": 1.0,
    "total_cost": 4.3,
    "seeds": [
      0,
      1,
      2,
      3,
      4,
      5,
      6,
      7,
      8,
      9
    ]
  },
  "full_cost": 6.3
};
