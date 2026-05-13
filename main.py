from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import pronotepy
import requests
import uvicorn

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class LoginData(BaseModel):
    platform: str
    url: str = ""
    username: str
    password: str

@app.post("/auth/login")
async def login(data: LoginData):
    try:
        if data.platform == "pronote":
            client = pronotepy.Client(
                data.url,
                username=data.username,
                password=data.password
            )
            return {
                "token": client.export_session(),
                "platform": "pronote",
                "student_name": client.info.name
            }

        elif data.platform == "ecoledirecte":
            url = "https://api.ecoledirecte.com/v3/login.awp"
            payload = f"data={{\"identifiant\":\"{data.username}\",\"motdepasse\":\"{data.password}\"}}"
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            res = requests.post(url, data=payload, headers=headers)
            body = res.json()
            if body["code"] != 200:
                raise HTTPException(status_code=401, detail="Identifiants incorrects")
            account = body["data"]["accounts"][0]
            return {
                "token": body["token"],
                "platform": "ecoledirecte",
                "student_name": f"{account['prenom']} {account['nom']}",
                "account_id": account["id"]
            }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=401, detail=str(e))

@app.get("/sync")
async def sync(platform: str, token: str, account_id: str = ""):
    try:
        if platform == "pronote":
            client = pronotepy.Client.from_session(token)
            
            grades = [{"title": g.subject.name, "value": g.grade, 
                       "coefficient": g.coefficient, "date": str(g.date),
                       "class_average": g.average} for g in client.current_period.grades]
            
            homeworks = [{"title": h.description[:100], 
                         "due_date": str(h.date),
                         "subject": h.subject.name} for h in client.homework(client.start_day)]
            
            schedule = []
            for lesson in client.lessons(client.start_day):
                schedule.append({
                    "subject": lesson.subject.name if lesson.subject else "Inconnu",
                    "teacher": lesson.teacher_name or "",
                    "room": lesson.classroom or "",
                    "start": str(lesson.start),
                    "end": str(lesson.end),
                    "cancelled": lesson.canceled
                })
            
            return {"grades": grades, "homeworks": homeworks, "schedule": schedule}

        elif platform == "ecoledirecte":
            headers = {"X-Token": token}
            
            # Notes
            notes_res = requests.post(
                f"https://api.ecoledirecte.com/v3/eleves/{account_id}/notes.awp?verbe=get",
                data="data={}", headers=headers
            ).json()
            
            grades = []
            for period in notes_res.get("data", {}).get("periodes", []):
                for subject in period.get("disciplines", []):
                    for note in subject.get("notes", []):
                        grades.append({
                            "title": note.get("devoir", ""),
                            "value": float(note.get("valeur", 0).replace(",", ".")),
                            "coefficient": float(note.get("coef", 1)),
                            "date": note.get("date", ""),
                            "subject": subject.get("discipline", "")
                        })
            
            return {"grades": grades, "homeworks": [], "schedule": []}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
