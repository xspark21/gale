from src.datos import series as d

df = d.current_data(d.DEFAULT_REGION)
print(type(df), getattr(df, "shape", None))
print(df.dtypes)
print(df.isna().sum())
print(df["timestamp"].min(), df["timestamp"].max(), getattr(df["timestamp"].dt, "tz", None))
net = d.network_hourly(df)
print(len(net))
print(net.tail(3))
print(net[["temp", "pm25", "aqi"]].isna().sum())
lat = d.latest_rows(df)
print((lat["aqi"] > d.ALERT_AQI).sum())
print(lat["aqi"].describe())
