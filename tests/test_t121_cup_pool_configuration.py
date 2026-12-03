from zucai.predict.parameters import PARAMS_PATH, read_parameters
from zucai.predict.pooled import configured_targets


def test_committed_cup_pool_configuration_routes_each_target_once():
    config, _ = read_parameters(PARAMS_PATH)
    routes = configured_targets(config["leagues"])
    expected = {
        "英联赛杯": "英格兰杯赛",
        "英足总杯": "英格兰杯赛",
        "英社区盾": "英格兰杯赛",
        "西国王杯": "西班牙杯赛",
        "西超杯": "西班牙杯赛",
        "日联赛杯": "日联赛杯",
        "韩国杯": "韩国杯",
        "亚冠精英": "亚冠精英",
        "德超杯": "德国杯",
        "意超杯": "意大利杯",
        "欧冠": "欧战",
        "欧协联": "欧战",
        "欧罗巴": "欧战",
    }
    assert {target: routes[target] for target in expected} == expected
    assert not routes.keys() & {"巴西杯", "解放者杯", "欧超杯", "法国杯", "荷兰杯", "亚冠乙"}

    for pool in set(expected.values()) - {"欧战"}:
        entry = config["leagues"][pool]
        assert entry["sources"] == ["apif", "fd", "jc"]
        assert entry["half_life_days"] == 365 and entry["selection_method"] == "fixed_untuned"
        assert entry["p2_ready"] is False and entry["draw_calibration"] is False
