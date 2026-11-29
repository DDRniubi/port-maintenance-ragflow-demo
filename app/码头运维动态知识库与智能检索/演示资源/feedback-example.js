// Actual shared-RAG publication and Qwen answers.
globalThis.KNOWLEDGE_FEEDBACK_EXAMPLE = {
  "generated_at": "2026-11-19T06:41:39.513969+00:00",
  "mode": "saved_actual_unified_rag_workflow",
  "stages": [
    {
      "session_id": "demo_20261118_155251_8c25",
      "unified": true,
      "scenario": {
        "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
        "work_order_id": "WO-DEMO-01",
        "title": "检查记录要求的来源范围纠正",
        "baseline_source_id": "V2",
        "scope": "只纠正原手册要求与软件演示字段的适用范围，不更改技术阈值。",
        "default_problem": "原问题指向原手册物理第 131 页。当前演示版本检索到的是 V2 软件测试字段，需要补充纠正依据，避免将演示字段理解为原手册新增要求。",
        "default_correction": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。",
        "sources": [
          {
            "source_id": "V1",
            "title": "公开原手册选页",
            "kind": "official_excerpt",
            "text": "l. Inspection reports. In addition to planning and carrying out an inspection program, it is necessary to store and analyze the data. Appendix E includes a sample inspection report form. Inspection reports must be signed and dated. They should be kept for the life of the rope and after its replacement. The report data should be compared with previous reports to identify trends. Include a recommendation to include inspection criteria for wire rope in the project O&M manual. Retain inspection records and old version(s) of inspection reports.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V1/钢丝绳手册摘录_V1.pdf",
            "pdf_sha256": "225a89c65585d603b7435376d1c34c9d3b2f6fa7194d0f7c6308fc612999aa99",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V1/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V1.pdf#page=7"
          },
          {
            "source_id": "V2",
            "title": "既有 V2 软件演示修订",
            "kind": "demo_revision",
            "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V2/钢丝绳手册摘录_V2_演示修订.pdf",
            "pdf_sha256": "0a115633dd29dc8cde8a15865969fdcd2fbe2a89739d1a6f41867fbd4c65ceee",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V2/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V2_%E6%BC%94%E7%A4%BA%E4%BF%AE%E8%AE%A2.pdf#page=7"
          },
          {
            "source_id": "node:p131-text-y296-x72",
            "title": "当前 RAG 命中对象 p131-text-y296-x72",
            "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
            "source_page": 131,
            "package_page": 7,
            "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
            "pdf_sha256": "ddfdc837c41cf52f17ff329a71a17050ac9af3cca5f714fc6d5fb3c87c2d04d7"
          }
        ],
        "provenance": "来源正文取自工程既有 SQLite 中的 PDF 解析节点，同时核对本地 PDF 的 SHA-256；没有重新制作或冒充官方修订。"
      },
      "generation": 4,
      "version": "R-0b966737a350",
      "current_document": null,
      "recheck": null,
      "current_query": null,
      "counts": {
        "published": 0,
        "indexed_chunks": 63
      },
      "events": [
        {
          "id": 1,
          "time": "2026-11-19T06:33:40.015373+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "V1",
            "request_id": "chatcmpl-0cdb9564-2257-9694-a468-b6087711649b"
          }
        },
        {
          "id": 2,
          "time": "2026-11-19T06:33:40.064306+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "base_version": "V1"
          }
        },
        {
          "id": 3,
          "time": "2026-11-19T06:33:40.861781+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "version": "R-6f0e262af81b",
            "generation": 2
          }
        },
        {
          "id": 4,
          "time": "2026-11-19T06:33:44.472355+00:00",
          "action": "query",
          "detail": {
            "question": "请说明 maintenance_note 是哪种字段，以及它是不是原手册新增的要求？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-259dcfd9-e0ba-92ac-b049-40d264824271"
          }
        },
        {
          "id": 5,
          "time": "2026-11-19T06:33:52.452379+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-eb6424cd-a031-9650-84c5-12a0bec22595"
          }
        },
        {
          "id": 6,
          "time": "2026-11-19T06:33:52.483687+00:00",
          "action": "submit_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "base_version": "R-6f0e262af81b"
          }
        },
        {
          "id": 7,
          "time": "2026-11-19T06:33:52.929151+00:00",
          "action": "publish_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "version": "R-eb679d05d546",
            "generation": 3
          }
        },
        {
          "id": 8,
          "time": "2026-11-19T06:33:57.743805+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-eb679d05d546",
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 9,
          "time": "2026-11-19T06:33:57.757099+00:00",
          "action": "recheck",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "passed": false,
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 10,
          "time": "2026-11-19T06:37:50.839811+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "base_version": "R-eb679d05d546"
          }
        },
        {
          "id": 11,
          "time": "2026-11-19T06:37:51.423737+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "version": "R-0b966737a350",
            "generation": 4
          }
        },
        {
          "id": 12,
          "time": "2026-11-19T06:41:34.317611+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-0b966737a350",
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302"
          }
        }
      ]
    },
    {
      "session_id": "demo_20261118_155251_8c25",
      "unified": true,
      "scenario": {
        "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
        "work_order_id": "WO-DEMO-01",
        "title": "检查记录要求的来源范围纠正",
        "baseline_source_id": "V2",
        "scope": "只纠正原手册要求与软件演示字段的适用范围，不更改技术阈值。",
        "default_problem": "原问题指向原手册物理第 131 页。当前演示版本检索到的是 V2 软件测试字段，需要补充纠正依据，避免将演示字段理解为原手册新增要求。",
        "default_correction": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。",
        "sources": [
          {
            "source_id": "V1",
            "title": "公开原手册选页",
            "kind": "official_excerpt",
            "text": "l. Inspection reports. In addition to planning and carrying out an inspection program, it is necessary to store and analyze the data. Appendix E includes a sample inspection report form. Inspection reports must be signed and dated. They should be kept for the life of the rope and after its replacement. The report data should be compared with previous reports to identify trends. Include a recommendation to include inspection criteria for wire rope in the project O&M manual. Retain inspection records and old version(s) of inspection reports.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V1/钢丝绳手册摘录_V1.pdf",
            "pdf_sha256": "225a89c65585d603b7435376d1c34c9d3b2f6fa7194d0f7c6308fc612999aa99",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V1/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V1.pdf#page=7"
          },
          {
            "source_id": "V2",
            "title": "既有 V2 软件演示修订",
            "kind": "demo_revision",
            "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V2/钢丝绳手册摘录_V2_演示修订.pdf",
            "pdf_sha256": "0a115633dd29dc8cde8a15865969fdcd2fbe2a89739d1a6f41867fbd4c65ceee",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V2/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V2_%E6%BC%94%E7%A4%BA%E4%BF%AE%E8%AE%A2.pdf#page=7"
          },
          {
            "source_id": "node:p131-text-y296-x72",
            "title": "当前 RAG 命中对象 p131-text-y296-x72",
            "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
            "source_page": 131,
            "package_page": 7,
            "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
            "pdf_sha256": "ddfdc837c41cf52f17ff329a71a17050ac9af3cca5f714fc6d5fb3c87c2d04d7"
          }
        ],
        "provenance": "来源正文取自工程既有 SQLite 中的 PDF 解析节点，同时核对本地 PDF 的 SHA-256；没有重新制作或冒充官方修订。"
      },
      "generation": 4,
      "version": "R-0b966737a350",
      "current_document": {
        "id": "D-0c23c85aa76e6505",
        "status": "DRAFT",
        "binding": "8a8636539ca2d1682cb97f88cf6e3319f581caca98b60bacfb93cf571f53ec51",
        "created_at": "2026-11-19T06:41:34.537497+00:00",
        "published_generation": null,
        "document_id": "FB-6E6F1981BCBC",
        "revision": 2,
        "version": "R-e79e7f524e4c",
        "urls": {
          "md": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.md",
          "html": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.html"
        },
        "error": "",
        "applicable": false,
        "payload": {
          "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
          "work_order_id": "WO-DEMO-01",
          "problem": "当前资料段落是软件演示字段，但原问题询问原手册要求，需要根据原手册依据纠正适用范围。",
          "correction": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。 maintenance_note 也是软件演示字段，不是原手册新增要求。",
          "evidence": [
            {
              "source_id": "V1",
              "quote": "l. Inspection reports. In addition to planning and carrying out an inspection program, it is necessary to store and analyze the data. Appendix E includes a sample inspection report form. Inspection reports must be signed and dated. They should be kept for the life of the rope and after its replacement. The report data should be compared with previous reports to identify trends. Include a recommendation to include inspection criteria for wire rope in the project O&M manual. Retain inspection records and old version(s) of inspection reports."
            },
            {
              "source_id": "node:p131-text-y296-x72",
              "quote": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment."
            }
          ],
          "before": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "question_sha256": "8ae70fe455b0f19a2c90d4fb253eef304b7e3184466e2bed4f3d8d236d49fec5",
            "generation": 4,
            "version": "R-0b966737a350",
            "status": "answered",
            "answer_mode": "qwen_api_raw_no_fallback",
            "answer": "根据原手册物理第131页的检查记录说明（演示修订内容），当前要求记录或保存的信息包括：record_id、image_id、source_page、inspector_name、inspection_date 和 document_version；此外，maintenance_note 是一个额外的软件演示字段，也包含在本次演示记录中。",
            "citations": [
              {
                "id": "E1",
                "quote": "each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
              },
              {
                "id": "E1",
                "quote": "maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
              }
            ],
            "evidence": [
              {
                "node_id": "p131-text-y296-x72",
                "kind": "text",
                "score": 0.514097931468792,
                "cosine_similarity": 0.514097931468792,
                "bm25_score": 4.989848360278233,
                "excerpt": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "context_nodes": [],
                "source_type": "user_revision",
                "source_pdf_page": 131,
                "package_pdf_page": 7,
                "source_printed_page": "8-11",
                "bbox": [
                  72.0,
                  295.28,
                  541.8,
                  376.28
                ],
                "version": "R-0b966737a350",
                "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                "image": null,
                "media_origin_source_page": null,
                "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                "source_document_id": "usace-wire-rope-controlled-excerpt",
                "document_revision": 4,
                "source_anchor": "",
                "feedback_scope": null,
                "source_references": [],
                "related_source_page": null,
                "feedback_applied": false,
                "ranking_score": 0.514097931468792,
                "id": "E1",
                "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
                "document_id": "usace-wire-rope-controlled-excerpt",
                "image_url": null
              }
            ],
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302",
            "cache_hit": true,
            "model": "qwen-plus",
            "retrieval": "原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权",
            "supporting_sources": [],
            "queried_at": "2026-11-19T06:41:34.510960+00:00"
          },
          "document_id": "FB-6E6F1981BCBC",
          "document_revision": 2,
          "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\V1\\钢丝绳手册摘录_V1.pdf"
        },
        "reuse": {
          "text_new": 1,
          "text_reused": 56,
          "image_new": 0,
          "image_reused": 6
        }
      },
      "recheck": null,
      "current_query": null,
      "counts": {
        "published": 0,
        "indexed_chunks": 63
      },
      "events": [
        {
          "id": 1,
          "time": "2026-11-19T06:33:40.015373+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "V1",
            "request_id": "chatcmpl-0cdb9564-2257-9694-a468-b6087711649b"
          }
        },
        {
          "id": 2,
          "time": "2026-11-19T06:33:40.064306+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "base_version": "V1"
          }
        },
        {
          "id": 3,
          "time": "2026-11-19T06:33:40.861781+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "version": "R-6f0e262af81b",
            "generation": 2
          }
        },
        {
          "id": 4,
          "time": "2026-11-19T06:33:44.472355+00:00",
          "action": "query",
          "detail": {
            "question": "请说明 maintenance_note 是哪种字段，以及它是不是原手册新增的要求？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-259dcfd9-e0ba-92ac-b049-40d264824271"
          }
        },
        {
          "id": 5,
          "time": "2026-11-19T06:33:52.452379+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-eb6424cd-a031-9650-84c5-12a0bec22595"
          }
        },
        {
          "id": 6,
          "time": "2026-11-19T06:33:52.483687+00:00",
          "action": "submit_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "base_version": "R-6f0e262af81b"
          }
        },
        {
          "id": 7,
          "time": "2026-11-19T06:33:52.929151+00:00",
          "action": "publish_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "version": "R-eb679d05d546",
            "generation": 3
          }
        },
        {
          "id": 8,
          "time": "2026-11-19T06:33:57.743805+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-eb679d05d546",
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 9,
          "time": "2026-11-19T06:33:57.757099+00:00",
          "action": "recheck",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "passed": false,
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 10,
          "time": "2026-11-19T06:37:50.839811+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "base_version": "R-eb679d05d546"
          }
        },
        {
          "id": 11,
          "time": "2026-11-19T06:37:51.423737+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "version": "R-0b966737a350",
            "generation": 4
          }
        },
        {
          "id": 12,
          "time": "2026-11-19T06:41:34.317611+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-0b966737a350",
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302"
          }
        },
        {
          "id": 13,
          "time": "2026-11-19T06:41:34.511968+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-0b966737a350",
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302"
          }
        },
        {
          "id": 14,
          "time": "2026-11-19T06:41:34.538001+00:00",
          "action": "submit_feedback",
          "detail": {
            "id": "D-0c23c85aa76e6505",
            "base_version": "R-0b966737a350"
          }
        }
      ]
    },
    {
      "session_id": "demo_20261118_155251_8c25",
      "unified": true,
      "scenario": {
        "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
        "work_order_id": "WO-DEMO-01",
        "title": "检查记录要求的来源范围纠正",
        "baseline_source_id": "V2",
        "scope": "只纠正原手册要求与软件演示字段的适用范围，不更改技术阈值。",
        "default_problem": "原问题指向原手册物理第 131 页。当前演示版本检索到的是 V2 软件测试字段，需要补充纠正依据，避免将演示字段理解为原手册新增要求。",
        "default_correction": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。",
        "sources": [
          {
            "source_id": "V1",
            "title": "公开原手册选页",
            "kind": "official_excerpt",
            "text": "l. Inspection reports. In addition to planning and carrying out an inspection program, it is necessary to store and analyze the data. Appendix E includes a sample inspection report form. Inspection reports must be signed and dated. They should be kept for the life of the rope and after its replacement. The report data should be compared with previous reports to identify trends. Include a recommendation to include inspection criteria for wire rope in the project O&M manual. Retain inspection records and old version(s) of inspection reports.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V1/钢丝绳手册摘录_V1.pdf",
            "pdf_sha256": "225a89c65585d603b7435376d1c34c9d3b2f6fa7194d0f7c6308fc612999aa99",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V1/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V1.pdf#page=7"
          },
          {
            "source_id": "V2",
            "title": "既有 V2 软件演示修订",
            "kind": "demo_revision",
            "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V2/钢丝绳手册摘录_V2_演示修订.pdf",
            "pdf_sha256": "0a115633dd29dc8cde8a15865969fdcd2fbe2a89739d1a6f41867fbd4c65ceee",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V2/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V2_%E6%BC%94%E7%A4%BA%E4%BF%AE%E8%AE%A2.pdf#page=7"
          }
        ],
        "provenance": "来源正文取自工程既有 SQLite 中的 PDF 解析节点，同时核对本地 PDF 的 SHA-256；没有重新制作或冒充官方修订。"
      },
      "generation": 5,
      "version": "R-e79e7f524e4c",
      "current_document": {
        "id": "D-0c23c85aa76e6505",
        "status": "PUBLISHED",
        "binding": "8a8636539ca2d1682cb97f88cf6e3319f581caca98b60bacfb93cf571f53ec51",
        "created_at": "2026-11-19T06:41:34.537497+00:00",
        "published_generation": 5,
        "document_id": "FB-6E6F1981BCBC",
        "revision": 2,
        "version": "R-e79e7f524e4c",
        "urls": {
          "md": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.md",
          "html": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.html"
        },
        "error": "",
        "applicable": true,
        "payload": {
          "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
          "work_order_id": "WO-DEMO-01",
          "problem": "当前资料段落是软件演示字段，但原问题询问原手册要求，需要根据原手册依据纠正适用范围。",
          "correction": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。 maintenance_note 也是软件演示字段，不是原手册新增要求。",
          "evidence": [
            {
              "source_id": "V1",
              "quote": "l. Inspection reports. In addition to planning and carrying out an inspection program, it is necessary to store and analyze the data. Appendix E includes a sample inspection report form. Inspection reports must be signed and dated. They should be kept for the life of the rope and after its replacement. The report data should be compared with previous reports to identify trends. Include a recommendation to include inspection criteria for wire rope in the project O&M manual. Retain inspection records and old version(s) of inspection reports."
            },
            {
              "source_id": "node:p131-text-y296-x72",
              "quote": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment."
            }
          ],
          "before": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "question_sha256": "8ae70fe455b0f19a2c90d4fb253eef304b7e3184466e2bed4f3d8d236d49fec5",
            "generation": 4,
            "version": "R-0b966737a350",
            "status": "answered",
            "answer_mode": "qwen_api_raw_no_fallback",
            "answer": "根据原手册物理第131页的检查记录说明（演示修订内容），当前要求记录或保存的信息包括：record_id、image_id、source_page、inspector_name、inspection_date 和 document_version；此外，maintenance_note 是一个额外的软件演示字段，也包含在本次演示记录中。",
            "citations": [
              {
                "id": "E1",
                "quote": "each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
              },
              {
                "id": "E1",
                "quote": "maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
              }
            ],
            "evidence": [
              {
                "node_id": "p131-text-y296-x72",
                "kind": "text",
                "score": 0.514097931468792,
                "cosine_similarity": 0.514097931468792,
                "bm25_score": 4.989848360278233,
                "excerpt": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "context_nodes": [],
                "source_type": "user_revision",
                "source_pdf_page": 131,
                "package_pdf_page": 7,
                "source_printed_page": "8-11",
                "bbox": [
                  72.0,
                  295.28,
                  541.8,
                  376.28
                ],
                "version": "R-0b966737a350",
                "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                "image": null,
                "media_origin_source_page": null,
                "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                "source_document_id": "usace-wire-rope-controlled-excerpt",
                "document_revision": 4,
                "source_anchor": "",
                "feedback_scope": null,
                "source_references": [],
                "related_source_page": null,
                "feedback_applied": false,
                "ranking_score": 0.514097931468792,
                "id": "E1",
                "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
                "document_id": "usace-wire-rope-controlled-excerpt",
                "image_url": null
              }
            ],
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302",
            "cache_hit": true,
            "model": "qwen-plus",
            "retrieval": "原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权",
            "supporting_sources": [],
            "queried_at": "2026-11-19T06:41:34.510960+00:00"
          },
          "document_id": "FB-6E6F1981BCBC",
          "document_revision": 2,
          "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\V1\\钢丝绳手册摘录_V1.pdf"
        },
        "reuse": {
          "text_new": 1,
          "text_reused": 56,
          "image_new": 0,
          "image_reused": 6
        }
      },
      "recheck": null,
      "current_query": null,
      "counts": {
        "published": 1,
        "indexed_chunks": 63
      },
      "events": [
        {
          "id": 1,
          "time": "2026-11-19T06:33:40.015373+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "V1",
            "request_id": "chatcmpl-0cdb9564-2257-9694-a468-b6087711649b"
          }
        },
        {
          "id": 2,
          "time": "2026-11-19T06:33:40.064306+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "base_version": "V1"
          }
        },
        {
          "id": 3,
          "time": "2026-11-19T06:33:40.861781+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "version": "R-6f0e262af81b",
            "generation": 2
          }
        },
        {
          "id": 4,
          "time": "2026-11-19T06:33:44.472355+00:00",
          "action": "query",
          "detail": {
            "question": "请说明 maintenance_note 是哪种字段，以及它是不是原手册新增的要求？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-259dcfd9-e0ba-92ac-b049-40d264824271"
          }
        },
        {
          "id": 5,
          "time": "2026-11-19T06:33:52.452379+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-eb6424cd-a031-9650-84c5-12a0bec22595"
          }
        },
        {
          "id": 6,
          "time": "2026-11-19T06:33:52.483687+00:00",
          "action": "submit_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "base_version": "R-6f0e262af81b"
          }
        },
        {
          "id": 7,
          "time": "2026-11-19T06:33:52.929151+00:00",
          "action": "publish_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "version": "R-eb679d05d546",
            "generation": 3
          }
        },
        {
          "id": 8,
          "time": "2026-11-19T06:33:57.743805+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-eb679d05d546",
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 9,
          "time": "2026-11-19T06:33:57.757099+00:00",
          "action": "recheck",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "passed": false,
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 10,
          "time": "2026-11-19T06:37:50.839811+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "base_version": "R-eb679d05d546"
          }
        },
        {
          "id": 11,
          "time": "2026-11-19T06:37:51.423737+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "version": "R-0b966737a350",
            "generation": 4
          }
        },
        {
          "id": 12,
          "time": "2026-11-19T06:41:34.317611+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-0b966737a350",
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302"
          }
        },
        {
          "id": 13,
          "time": "2026-11-19T06:41:34.511968+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-0b966737a350",
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302"
          }
        },
        {
          "id": 14,
          "time": "2026-11-19T06:41:34.538001+00:00",
          "action": "submit_feedback",
          "detail": {
            "id": "D-0c23c85aa76e6505",
            "base_version": "R-0b966737a350"
          }
        },
        {
          "id": 15,
          "time": "2026-11-19T06:41:35.009523+00:00",
          "action": "publish_feedback",
          "detail": {
            "id": "D-0c23c85aa76e6505",
            "version": "R-e79e7f524e4c",
            "generation": 5
          }
        }
      ]
    },
    {
      "session_id": "demo_20261118_155251_8c25",
      "unified": true,
      "scenario": {
        "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
        "work_order_id": "WO-DEMO-01",
        "title": "检查记录要求的来源范围纠正",
        "baseline_source_id": "V2",
        "scope": "只纠正原手册要求与软件演示字段的适用范围，不更改技术阈值。",
        "default_problem": "原问题指向原手册物理第 131 页。当前演示版本检索到的是 V2 软件测试字段，需要补充纠正依据，避免将演示字段理解为原手册新增要求。",
        "default_correction": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。",
        "sources": [
          {
            "source_id": "V1",
            "title": "公开原手册选页",
            "kind": "official_excerpt",
            "text": "l. Inspection reports. In addition to planning and carrying out an inspection program, it is necessary to store and analyze the data. Appendix E includes a sample inspection report form. Inspection reports must be signed and dated. They should be kept for the life of the rope and after its replacement. The report data should be compared with previous reports to identify trends. Include a recommendation to include inspection criteria for wire rope in the project O&M manual. Retain inspection records and old version(s) of inspection reports.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V1/钢丝绳手册摘录_V1.pdf",
            "pdf_sha256": "225a89c65585d603b7435376d1c34c9d3b2f6fa7194d0f7c6308fc612999aa99",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V1/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V1.pdf#page=7"
          },
          {
            "source_id": "V2",
            "title": "既有 V2 软件演示修订",
            "kind": "demo_revision",
            "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged.",
            "node_id": "p131-text-y296-x72",
            "source_page": 131,
            "package_page": 7,
            "pdf_relative": "datasets/dynamic_kb_demo_materials_v1/V2/钢丝绳手册摘录_V2_演示修订.pdf",
            "pdf_sha256": "0a115633dd29dc8cde8a15865969fdcd2fbe2a89739d1a6f41867fbd4c65ceee",
            "source_database": "outputs/dynamic_kb_qwen_validation_20261103/final_validation/knowledge.sqlite",
            "url": "/datasets/dynamic_kb_demo_materials_v1/V2/%E9%92%A2%E4%B8%9D%E7%BB%B3%E6%89%8B%E5%86%8C%E6%91%98%E5%BD%95_V2_%E6%BC%94%E7%A4%BA%E4%BF%AE%E8%AE%A2.pdf#page=7"
          },
          {
            "source_id": "node:p131-text-y296-x72",
            "title": "当前 RAG 命中对象 p131-text-y296-x72",
            "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
            "source_page": 131,
            "package_page": 7,
            "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
            "pdf_sha256": "ddfdc837c41cf52f17ff329a71a17050ac9af3cca5f714fc6d5fb3c87c2d04d7"
          }
        ],
        "provenance": "来源正文取自工程既有 SQLite 中的 PDF 解析节点，同时核对本地 PDF 的 SHA-256；没有重新制作或冒充官方修订。"
      },
      "generation": 5,
      "version": "R-e79e7f524e4c",
      "current_document": {
        "id": "D-0c23c85aa76e6505",
        "status": "PUBLISHED",
        "binding": "8a8636539ca2d1682cb97f88cf6e3319f581caca98b60bacfb93cf571f53ec51",
        "created_at": "2026-11-19T06:41:34.537497+00:00",
        "published_generation": 5,
        "document_id": "FB-6E6F1981BCBC",
        "revision": 2,
        "version": "R-e79e7f524e4c",
        "urls": {
          "md": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.md",
          "html": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.html"
        },
        "error": "",
        "applicable": true,
        "payload": {
          "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
          "work_order_id": "WO-DEMO-01",
          "problem": "当前资料段落是软件演示字段，但原问题询问原手册要求，需要根据原手册依据纠正适用范围。",
          "correction": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。 maintenance_note 也是软件演示字段，不是原手册新增要求。",
          "evidence": [
            {
              "source_id": "V1",
              "quote": "l. Inspection reports. In addition to planning and carrying out an inspection program, it is necessary to store and analyze the data. Appendix E includes a sample inspection report form. Inspection reports must be signed and dated. They should be kept for the life of the rope and after its replacement. The report data should be compared with previous reports to identify trends. Include a recommendation to include inspection criteria for wire rope in the project O&M manual. Retain inspection records and old version(s) of inspection reports."
            },
            {
              "source_id": "node:p131-text-y296-x72",
              "quote": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment."
            }
          ],
          "before": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "question_sha256": "8ae70fe455b0f19a2c90d4fb253eef304b7e3184466e2bed4f3d8d236d49fec5",
            "generation": 4,
            "version": "R-0b966737a350",
            "status": "answered",
            "answer_mode": "qwen_api_raw_no_fallback",
            "answer": "根据原手册物理第131页的检查记录说明（演示修订内容），当前要求记录或保存的信息包括：record_id、image_id、source_page、inspector_name、inspection_date 和 document_version；此外，maintenance_note 是一个额外的软件演示字段，也包含在本次演示记录中。",
            "citations": [
              {
                "id": "E1",
                "quote": "each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
              },
              {
                "id": "E1",
                "quote": "maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
              }
            ],
            "evidence": [
              {
                "node_id": "p131-text-y296-x72",
                "kind": "text",
                "score": 0.514097931468792,
                "cosine_similarity": 0.514097931468792,
                "bm25_score": 4.989848360278233,
                "excerpt": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "context_nodes": [],
                "source_type": "user_revision",
                "source_pdf_page": 131,
                "package_pdf_page": 7,
                "source_printed_page": "8-11",
                "bbox": [
                  72.0,
                  295.28,
                  541.8,
                  376.28
                ],
                "version": "R-0b966737a350",
                "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                "image": null,
                "media_origin_source_page": null,
                "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                "source_document_id": "usace-wire-rope-controlled-excerpt",
                "document_revision": 4,
                "source_anchor": "",
                "feedback_scope": null,
                "source_references": [],
                "related_source_page": null,
                "feedback_applied": false,
                "ranking_score": 0.514097931468792,
                "id": "E1",
                "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
                "document_id": "usace-wire-rope-controlled-excerpt",
                "image_url": null
              }
            ],
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302",
            "cache_hit": true,
            "model": "qwen-plus",
            "retrieval": "原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权",
            "supporting_sources": [],
            "queried_at": "2026-11-19T06:41:34.510960+00:00"
          },
          "document_id": "FB-6E6F1981BCBC",
          "document_revision": 2,
          "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\V1\\钢丝绳手册摘录_V1.pdf",
          "recheck": {
            "document_id": "D-0c23c85aa76e6505",
            "before": {
              "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
              "question_sha256": "8ae70fe455b0f19a2c90d4fb253eef304b7e3184466e2bed4f3d8d236d49fec5",
              "generation": 4,
              "version": "R-0b966737a350",
              "status": "answered",
              "answer_mode": "qwen_api_raw_no_fallback",
              "answer": "根据原手册物理第131页的检查记录说明（演示修订内容），当前要求记录或保存的信息包括：record_id、image_id、source_page、inspector_name、inspection_date 和 document_version；此外，maintenance_note 是一个额外的软件演示字段，也包含在本次演示记录中。",
              "citations": [
                {
                  "id": "E1",
                  "quote": "each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version.",
                  "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
                },
                {
                  "id": "E1",
                  "quote": "maintenance_note is an additional software demonstration field, not a USACE amendment.",
                  "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
                }
              ],
              "evidence": [
                {
                  "node_id": "p131-text-y296-x72",
                  "kind": "text",
                  "score": 0.514097931468792,
                  "cosine_similarity": 0.514097931468792,
                  "bm25_score": 4.989848360278233,
                  "excerpt": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                  "context_nodes": [],
                  "source_type": "user_revision",
                  "source_pdf_page": 131,
                  "package_pdf_page": 7,
                  "source_printed_page": "8-11",
                  "bbox": [
                    72.0,
                    295.28,
                    541.8,
                    376.28
                  ],
                  "version": "R-0b966737a350",
                  "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                  "image": null,
                  "media_origin_source_page": null,
                  "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                  "source_document_id": "usace-wire-rope-controlled-excerpt",
                  "document_revision": 4,
                  "source_anchor": "",
                  "feedback_scope": null,
                  "source_references": [],
                  "related_source_page": null,
                  "feedback_applied": false,
                  "ranking_score": 0.514097931468792,
                  "id": "E1",
                  "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                  "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
                  "document_id": "usace-wire-rope-controlled-excerpt",
                  "image_url": null
                }
              ],
              "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302",
              "cache_hit": true,
              "model": "qwen-plus",
              "retrieval": "原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权",
              "supporting_sources": [],
              "queried_at": "2026-11-19T06:41:34.510960+00:00"
            },
            "after": {
              "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
              "question_sha256": "8ae70fe455b0f19a2c90d4fb253eef304b7e3184466e2bed4f3d8d236d49fec5",
              "generation": 5,
              "version": "R-e79e7f524e4c",
              "status": "answered",
              "answer_mode": "qwen_api_raw_no_fallback",
              "answer": "根据原手册物理第131页的检查记录说明，当前要求记录或保存的信息包括：检查报告需签名并注明日期；在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。",
              "citations": [
                {
                  "id": "E1",
                  "quote": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。",
                  "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.html"
                }
              ],
              "evidence": [
                {
                  "node_id": "feedback:FB-6E6F1981BCBC",
                  "kind": "text",
                  "score": 0.7949530992797793,
                  "cosine_similarity": 0.7949530992797793,
                  "bm25_score": 5.721581414502955,
                  "excerpt": "原问题：请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？\n纠正说明：原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。 maintenance_note 也是软件演示字段，不是原手册新增要求。",
                  "context_nodes": [],
                  "source_type": "user_feedback",
                  "source_pdf_page": 1,
                  "package_pdf_page": 1,
                  "source_printed_page": "反馈文档",
                  "bbox": [
                    0,
                    0,
                    500,
                    500
                  ],
                  "version": "R-e79e7f524e4c",
                  "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-0c23c85aa76e6505\\source.html",
                  "image": null,
                  "media_origin_source_page": null,
                  "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-0c23c85aa76e6505\\source.html",
                  "source_document_id": "FB-6E6F1981BCBC",
                  "document_revision": 2,
                  "source_anchor": "",
                  "feedback_scope": {
                    "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
                    "work_order_id": "WO-DEMO-01",
                    "source_version": "R-0b966737a350"
                  },
                  "source_references": [
                    {
                      "node_id": "p131-text-y296-x72",
                      "content_hash": "f1967e4cc8c8ca15722c8d52862e667fd3f70db98f3b3db79cfb1bc2b280c9a1"
                    }
                  ],
                  "related_source_page": 131,
                  "feedback_applied": true,
                  "ranking_score": 0.9539437191357352,
                  "id": "E1",
                  "text": "原问题：请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？\n纠正说明：原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。 maintenance_note 也是软件演示字段，不是原手册新增要求。",
                  "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.html",
                  "document_id": "FB-6E6F1981BCBC",
                  "image_url": null
                },
                {
                  "node_id": "p131-text-y296-x72",
                  "kind": "text",
                  "score": 0.514097931468792,
                  "cosine_similarity": 0.514097931468792,
                  "bm25_score": 5.003648203310807,
                  "excerpt": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                  "context_nodes": [],
                  "source_type": "user_revision",
                  "source_pdf_page": 131,
                  "package_pdf_page": 7,
                  "source_printed_page": "8-11",
                  "bbox": [
                    72.0,
                    295.28,
                    541.8,
                    376.28
                  ],
                  "version": "R-e79e7f524e4c",
                  "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                  "image": null,
                  "media_origin_source_page": null,
                  "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
                  "source_document_id": "usace-wire-rope-controlled-excerpt",
                  "document_revision": 4,
                  "source_anchor": "",
                  "feedback_scope": null,
                  "source_references": [],
                  "related_source_page": null,
                  "feedback_applied": false,
                  "ranking_score": 0.514097931468792,
                  "id": "E2",
                  "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
                  "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
                  "document_id": "usace-wire-rope-controlled-excerpt",
                  "image_url": null
                }
              ],
              "request_id": "chatcmpl-4ff5e995-4947-9f11-b171-bfe226083ab6",
              "cache_hit": false,
              "model": "qwen-plus",
              "retrieval": "原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权",
              "supporting_sources": [],
              "queried_at": "2026-11-19T06:41:39.505740+00:00"
            },
            "checks": [
              {
                "name": "使用完全相同的原问题",
                "passed": true
              },
              {
                "name": "原 RAG 有效版本已推进",
                "passed": true
              },
              {
                "name": "同一索引实际命中反馈文档",
                "passed": true
              },
              {
                "name": "千问回答通过逐字引用校验",
                "passed": true
              },
              {
                "name": "千问实际引用了本次反馈",
                "passed": true
              }
            ],
            "passed": true,
            "time": "2026-11-19T06:41:39.513969+00:00"
          }
        },
        "reuse": {
          "text_new": 1,
          "text_reused": 56,
          "image_new": 0,
          "image_reused": 6
        }
      },
      "recheck": {
        "document_id": "D-0c23c85aa76e6505",
        "before": {
          "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
          "question_sha256": "8ae70fe455b0f19a2c90d4fb253eef304b7e3184466e2bed4f3d8d236d49fec5",
          "generation": 4,
          "version": "R-0b966737a350",
          "status": "answered",
          "answer_mode": "qwen_api_raw_no_fallback",
          "answer": "根据原手册物理第131页的检查记录说明（演示修订内容），当前要求记录或保存的信息包括：record_id、image_id、source_page、inspector_name、inspection_date 和 document_version；此外，maintenance_note 是一个额外的软件演示字段，也包含在本次演示记录中。",
          "citations": [
            {
              "id": "E1",
              "quote": "each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version.",
              "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
            },
            {
              "id": "E1",
              "quote": "maintenance_note is an additional software demonstration field, not a USACE amendment.",
              "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html"
            }
          ],
          "evidence": [
            {
              "node_id": "p131-text-y296-x72",
              "kind": "text",
              "score": 0.514097931468792,
              "cosine_similarity": 0.514097931468792,
              "bm25_score": 4.989848360278233,
              "excerpt": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
              "context_nodes": [],
              "source_type": "user_revision",
              "source_pdf_page": 131,
              "package_pdf_page": 7,
              "source_printed_page": "8-11",
              "bbox": [
                72.0,
                295.28,
                541.8,
                376.28
              ],
              "version": "R-0b966737a350",
              "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
              "image": null,
              "media_origin_source_page": null,
              "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
              "source_document_id": "usace-wire-rope-controlled-excerpt",
              "document_revision": 4,
              "source_anchor": "",
              "feedback_scope": null,
              "source_references": [],
              "related_source_page": null,
              "feedback_applied": false,
              "ranking_score": 0.514097931468792,
              "id": "E1",
              "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
              "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
              "document_id": "usace-wire-rope-controlled-excerpt",
              "image_url": null
            }
          ],
          "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302",
          "cache_hit": true,
          "model": "qwen-plus",
          "retrieval": "原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权",
          "supporting_sources": [],
          "queried_at": "2026-11-19T06:41:34.510960+00:00"
        },
        "after": {
          "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
          "question_sha256": "8ae70fe455b0f19a2c90d4fb253eef304b7e3184466e2bed4f3d8d236d49fec5",
          "generation": 5,
          "version": "R-e79e7f524e4c",
          "status": "answered",
          "answer_mode": "qwen_api_raw_no_fallback",
          "answer": "根据原手册物理第131页的检查记录说明，当前要求记录或保存的信息包括：检查报告需签名并注明日期；在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。",
          "citations": [
            {
              "id": "E1",
              "quote": "原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。",
              "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.html"
            }
          ],
          "evidence": [
            {
              "node_id": "feedback:FB-6E6F1981BCBC",
              "kind": "text",
              "score": 0.7949530992797793,
              "cosine_similarity": 0.7949530992797793,
              "bm25_score": 5.721581414502955,
              "excerpt": "原问题：请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？\n纠正说明：原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。 maintenance_note 也是软件演示字段，不是原手册新增要求。",
              "context_nodes": [],
              "source_type": "user_feedback",
              "source_pdf_page": 1,
              "package_pdf_page": 1,
              "source_printed_page": "反馈文档",
              "bbox": [
                0,
                0,
                500,
                500
              ],
              "version": "R-e79e7f524e4c",
              "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-0c23c85aa76e6505\\source.html",
              "image": null,
              "media_origin_source_page": null,
              "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-0c23c85aa76e6505\\source.html",
              "source_document_id": "FB-6E6F1981BCBC",
              "document_revision": 2,
              "source_anchor": "",
              "feedback_scope": {
                "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
                "work_order_id": "WO-DEMO-01",
                "source_version": "R-0b966737a350"
              },
              "source_references": [
                {
                  "node_id": "p131-text-y296-x72",
                  "content_hash": "f1967e4cc8c8ca15722c8d52862e667fd3f70db98f3b3db79cfb1bc2b280c9a1"
                }
              ],
              "related_source_page": 131,
              "feedback_applied": true,
              "ranking_score": 0.9539437191357352,
              "id": "E1",
              "text": "原问题：请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？\n纠正说明：原手册要求检查报告签名并注明日期，在钢丝绳整个使用寿命及更换后保存报告；将检查数据与历史报告比较以识别趋势；将钢丝绳检查标准建议纳入项目运维手册；保留检查记录及旧版检查报告。record_id、image_id、source_page、inspector_name、inspection_date、document_version 是既有 V2 软件演示修订中的字段，应明确标注为模拟内容，不能作为原手册新增要求。 maintenance_note 也是软件演示字段，不是原手册新增要求。",
              "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-0c23c85aa76e6505/source.html",
              "document_id": "FB-6E6F1981BCBC",
              "image_url": null
            },
            {
              "node_id": "p131-text-y296-x72",
              "kind": "text",
              "score": 0.514097931468792,
              "cosine_similarity": 0.514097931468792,
              "bm25_score": 5.003648203310807,
              "excerpt": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
              "context_nodes": [],
              "source_type": "user_revision",
              "source_pdf_page": 131,
              "package_pdf_page": 7,
              "source_printed_page": "8-11",
              "bbox": [
                72.0,
                295.28,
                541.8,
                376.28
              ],
              "version": "R-e79e7f524e4c",
              "pdf": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
              "image": null,
              "media_origin_source_page": null,
              "source_file": "C:\\Users\\17333\\Desktop\\WinClip-master\\知识库与RAG工程\\outputs\\dynamic_kb_presentation_20261104\\sessions\\demo_20261118_155251_8c25\\workbench\\D-450ead624393a0b6\\source.html",
              "source_document_id": "usace-wire-rope-controlled-excerpt",
              "document_revision": 4,
              "source_anchor": "",
              "feedback_scope": null,
              "source_references": [],
              "related_source_page": null,
              "feedback_applied": false,
              "ranking_score": 0.514097931468792,
              "id": "E2",
              "text": "l. DEMO ONLY - inspection record amendment (not a USACE revision). For this software test, each demonstration record includes record_id, image_id, source_page, inspector_name, inspection_date and document_version. The sample record_id is DEMO-ROPE-002; document_version is V2. This synthetic paragraph tests text updates and source tracing only. Technical thresholds elsewhere in the source remain unchanged. DEMO ONLY - maintenance_note is an additional software demonstration field, not a USACE amendment.",
              "url": "/outputs/dynamic_kb_presentation_20261104/sessions/demo_20261118_155251_8c25/workbench/D-450ead624393a0b6/source.html",
              "document_id": "usace-wire-rope-controlled-excerpt",
              "image_url": null
            }
          ],
          "request_id": "chatcmpl-4ff5e995-4947-9f11-b171-bfe226083ab6",
          "cache_hit": false,
          "model": "qwen-plus",
          "retrieval": "原 MultimodalStore：BM25 + 文本向量 + 反馈适用性过滤与加权",
          "supporting_sources": [],
          "queried_at": "2026-11-19T06:41:39.505740+00:00"
        },
        "checks": [
          {
            "name": "使用完全相同的原问题",
            "passed": true
          },
          {
            "name": "原 RAG 有效版本已推进",
            "passed": true
          },
          {
            "name": "同一索引实际命中反馈文档",
            "passed": true
          },
          {
            "name": "千问回答通过逐字引用校验",
            "passed": true
          },
          {
            "name": "千问实际引用了本次反馈",
            "passed": true
          }
        ],
        "passed": true,
        "time": "2026-11-19T06:41:39.513969+00:00"
      },
      "current_query": null,
      "counts": {
        "published": 1,
        "indexed_chunks": 63
      },
      "events": [
        {
          "id": 1,
          "time": "2026-11-19T06:33:40.015373+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "V1",
            "request_id": "chatcmpl-0cdb9564-2257-9694-a468-b6087711649b"
          }
        },
        {
          "id": 2,
          "time": "2026-11-19T06:33:40.064306+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "base_version": "V1"
          }
        },
        {
          "id": 3,
          "time": "2026-11-19T06:33:40.861781+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-ae04fb2ef4c5687f",
            "version": "R-6f0e262af81b",
            "generation": 2
          }
        },
        {
          "id": 4,
          "time": "2026-11-19T06:33:44.472355+00:00",
          "action": "query",
          "detail": {
            "question": "请说明 maintenance_note 是哪种字段，以及它是不是原手册新增的要求？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-259dcfd9-e0ba-92ac-b049-40d264824271"
          }
        },
        {
          "id": 5,
          "time": "2026-11-19T06:33:52.452379+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-6f0e262af81b",
            "request_id": "chatcmpl-eb6424cd-a031-9650-84c5-12a0bec22595"
          }
        },
        {
          "id": 6,
          "time": "2026-11-19T06:33:52.483687+00:00",
          "action": "submit_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "base_version": "R-6f0e262af81b"
          }
        },
        {
          "id": 7,
          "time": "2026-11-19T06:33:52.929151+00:00",
          "action": "publish_feedback",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "version": "R-eb679d05d546",
            "generation": 3
          }
        },
        {
          "id": 8,
          "time": "2026-11-19T06:33:57.743805+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-eb679d05d546",
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 9,
          "time": "2026-11-19T06:33:57.757099+00:00",
          "action": "recheck",
          "detail": {
            "id": "D-63ba397820e4ab0d",
            "passed": false,
            "request_id": "chatcmpl-778d2f93-ad4a-9317-9e3a-3451efc905ba"
          }
        },
        {
          "id": 10,
          "time": "2026-11-19T06:37:50.839811+00:00",
          "action": "submit_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "base_version": "R-eb679d05d546"
          }
        },
        {
          "id": 11,
          "time": "2026-11-19T06:37:51.423737+00:00",
          "action": "publish_text",
          "detail": {
            "id": "D-450ead624393a0b6",
            "version": "R-0b966737a350",
            "generation": 4
          }
        },
        {
          "id": 12,
          "time": "2026-11-19T06:41:34.317611+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-0b966737a350",
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302"
          }
        },
        {
          "id": 13,
          "time": "2026-11-19T06:41:34.511968+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-0b966737a350",
            "request_id": "chatcmpl-3b16bf47-89d9-9ca0-a1bb-206bff924302"
          }
        },
        {
          "id": 14,
          "time": "2026-11-19T06:41:34.538001+00:00",
          "action": "submit_feedback",
          "detail": {
            "id": "D-0c23c85aa76e6505",
            "base_version": "R-0b966737a350"
          }
        },
        {
          "id": 15,
          "time": "2026-11-19T06:41:35.009523+00:00",
          "action": "publish_feedback",
          "detail": {
            "id": "D-0c23c85aa76e6505",
            "version": "R-e79e7f524e4c",
            "generation": 5
          }
        },
        {
          "id": 16,
          "time": "2026-11-19T06:41:39.506787+00:00",
          "action": "query",
          "detail": {
            "question": "请根据原手册物理第131页的检查记录说明，回答当前要求记录或保存哪些信息？",
            "version": "R-e79e7f524e4c",
            "request_id": "chatcmpl-4ff5e995-4947-9f11-b171-bfe226083ab6"
          }
        },
        {
          "id": 17,
          "time": "2026-11-19T06:41:39.520793+00:00",
          "action": "recheck",
          "detail": {
            "id": "D-0c23c85aa76e6505",
            "passed": true,
            "request_id": "chatcmpl-4ff5e995-4947-9f11-b171-bfe226083ab6"
          }
        }
      ]
    }
  ]
};
