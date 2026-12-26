# Creating Clothes

```json
{
    "cloth": {
        "name": "Hoodie",
        "type": "cloth",
        "id": "arms",
        "builder": true,
        "hide_cloth": [
            "hair"
        ],
        "allow_type": [
            "consumable_ammo",
            "trash",
            "text",
            "map",
            "utility",
            "consumable_medication",
            "consumable_drugs",
            "consumable_food",
            "consumable_drink",
            "recipe",
            "car_key"
        ],
        "disallow_type": [
            "container",
            "resource"
        ],
        "properties": {
            "defence": 0,
            "capacity": 2,
            "durability": {
                "min": 1,
                "max": 100
            },
            "sprite": "arms/arms_hoodie.png",
            "face": "arms/face_arms_hoodie.png"
        },
        "spawn": {
            "chance": 1
        }
    }
}
```