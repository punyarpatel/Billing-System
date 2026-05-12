from PIL import Image

# open your image (replace 'logo.png' with your image name)
img = Image.open("assets/logo.png")
img = img.convert("RGBA")

# create icon with common sizes
sizes = [(16,16), (32,32), (48,48), (64,64), (128,128), (256,256)]
img.save("assets/app_icon.ico", format="ICO", sizes=sizes)

print("✅ Icon saved as assets/app_icon.ico")
