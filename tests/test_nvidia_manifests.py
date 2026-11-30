import json

import httpx

from model_monitor.connectors.nvidia import NVIDIAConnector


def test_manifest_discovery_adds_non_gateway_models(tmp_path):
    manifest = tmp_path / "retrieval.json"
    manifest.write_text(json.dumps({
        "model_id": "nvidia/nv-retriever",
        "modality": "reranking",
        "protocol": "nvidia_retrieval_rest",
        "execution_mode": "nim_container_downloadable",
        "service": "retrieval",
    }))
    def handler(request):
        return httpx.Response(200, json={"data": []})
    connector = NVIDIAConnector(transport=httpx.MockTransport(handler))
    models = connector.discover(online=True, manifest_paths=[str(manifest)])
    assert len(models) == 1
    model = models[0]
    assert model.source == "manifest"
    assert model.model_id == "nvidia/nv-retriever"
    assert model.modality == "reranking"
    assert model.protocol == "nvidia_retrieval_rest"
    assert model.execution_mode == "nim_container_downloadable"
    assert "service" not in model.metadata
