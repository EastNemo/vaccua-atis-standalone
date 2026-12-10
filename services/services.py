def cloud_type_convertor(percent):
    if percent is None:
        return 'FRW'
    if percent < 25:
        return "FEW"
    if percent < 50:
        return "SCT"
    if percent < 87:
        return "BKN"
    elif percent <= 100:
        return "OVC"
    else:
        return 'FEW'

def clouds_base_calc(temp, dew_point):
    base = ((temp - dew_point) / 2.5) * 1000
    return round(base)