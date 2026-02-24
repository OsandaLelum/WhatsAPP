import requests

url = "http://172.20.245.28/GRIO/new.php"  # change to your endpoint
response = requests.get(url, timeout=30)

print("STATUS:", response.status_code)
print("CONTENT-TYPE:", response.headers.get("Content-Type"))
print("FIRST 300 CHARS:\n", response.text[:300])
