import copy
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_qrcode import QRcode
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import json 
import os 

# --- Flask Initialization and Configuration ---
app = Flask(__name__)
app.secret_key = 'cricket-score-key'

# Database Configuration (Using a simple SQLite file)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///cricket_history.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)
QRcode(app)

# --- Define Database Models ---
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False) # Simple clear-text password for this demo

class Match(db.Model):
# ... (Match model unchanged) ...
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False) # Link to admin
    team1 = db.Column(db.String(80), nullable=False)
    team2 = db.Column(db.String(80), nullable=False)
    total_overs = db.Column(db.Integer, nullable=False)
    winning_team = db.Column(db.String(80))
    result_summary = db.Column(db.String(255))
    match_date = db.Column(db.DateTime, default=datetime.utcnow)
    
    innings = db.relationship('Innings', backref='match', lazy=True)

class Innings(db.Model):
# ... (Innings model unchanged) ...
    id = db.Column(db.Integer, primary_key=True)
    match_id = db.Column(db.Integer, db.ForeignKey('match.id'), nullable=False)
    batting_team = db.Column(db.String(80), nullable=False)
    runs = db.Column(db.Integer)
    wickets = db.Column(db.Integer)
    balls = db.Column(db.Integer)
    
    player_stats = db.relationship('PlayerStat', backref='innings', lazy=True)

class PlayerStat(db.Model):
# ... (PlayerStat model unchanged) ...
    id = db.Column(db.Integer, primary_key=True)
    innings_id = db.Column(db.Integer, db.ForeignKey('innings.id'), nullable=False)
    player_name = db.Column(db.String(80), nullable=False)
    is_batter = db.Column(db.Boolean, default=True)
    
    bat_runs = db.Column(db.Integer, default=0)
    bat_balls = db.Column(db.Integer, default=0)
    fours = db.Column(db.Integer, default=0)
    sixes = db.Column(db.Integer, default=0)
    
    bowl_balls = db.Column(db.Integer, default=0)
    bowl_runs = db.Column(db.Integer, default=0)
    bowl_wickets = db.Column(db.Integer, default=0)
    
# --- Live Score Model (Now filtered by admin_id) ---
class LiveScore(db.Model):
# ... (Live Score model unchanged) ...
    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True) # Link to admin
    
    is_active = db.Column(db.Boolean, default=False)
    team1 = db.Column(db.String(80))
    team2 = db.Column(db.String(80))
    total_overs = db.Column(db.Integer)
    batting_team = db.Column(db.String(80))
    first_innings_over = db.Column(db.Boolean, default=False)
    team1_score = db.Column(db.Integer)
    target = db.Column(db.Integer)
    
    runs = db.Column(db.Integer)
    wickets = db.Column(db.Integer)
    balls = db.Column(db.Integer)
    extras = db.Column(db.Integer)
    recent_overs_json = db.Column(db.String(512)) # Stored as JSON string
    
    score_json = db.Column(db.String(1024))
    bowlers_json = db.Column(db.String(1024))
    current_bowler = db.Column(db.String(80))
    striker = db.Column(db.String(80))


# --- Database Utility Functions (omitted for brevity, unchanged) ---

def _save_player_stats(innings_id, stats_dict, is_batter):
    # Implementation omitted for brevity. Assumed to be correct.
    if is_batter:
        for key in ['batter1', 'batter2']:
            stats = stats_dict.get(key, {})
            if stats.get('name'):
                db.session.add(PlayerStat(
                    innings_id=innings_id, player_name=stats['name'], is_batter=True,
                    bat_runs=stats.get('runs', 0), bat_balls=stats.get('balls', 0),
                    fours=stats.get('fours', 0), sixes=stats.get('sixes', 0)
                ))
    else:
        for name, stats in stats_dict.items():
            db.session.add(PlayerStat(
                innings_id=innings_id, player_name=name, is_batter=False,
                bowl_balls=stats.get('balls', 0), bowl_runs=stats.get('runs', 0),
                bowl_wickets=stats.get('wickets', 0)
            ))

def save_match_history(result_text, admin_id):
    """Saves the completed match data to the history database, linked to admin_id."""
    from flask import session 
    
    winner = None
    if 'won by' in result_text:
        winner = result_text.split(' won by')[0].strip()
    elif 'Match Tied' in result_text:
        winner = 'Tied'

    try:
        new_match = Match(
            admin_id=admin_id, # Link to the current admin
            team1=session.get('team1'),
            team2=session.get('team2'),
            total_overs=session.get('total_overs'),
            winning_team=winner,
            result_summary=result_text,
            match_date=datetime.utcnow()
        )
        db.session.add(new_match)
        db.session.flush()

        # ... (Innings 1 and 2 saving logic, unchanged) ...
        # Process Innings 1 
        innings1_data = session.get('innings1_stats', {})
        innings1 = Innings(
            match_id=new_match.id,
            batting_team=session.get('team1'),
            runs=session.get('team1_score', 0),
            wickets=session.get('team1_wickets', 0),
            balls=innings1_data.get('total_balls', session.get('total_overs', 0) * 6)
        )
        db.session.add(innings1)
        db.session.flush()
        
        _save_player_stats(innings1.id, innings1_data.get('score', {}), True)
        _save_player_stats(innings1.id, innings1_data.get('bowlers', {}), False)

        # Process Innings 2 
        innings2 = Innings(
            match_id=new_match.id,
            batting_team=session.get('team2'),
            runs=session.get('runs', 0),
            wickets=session.get('wickets', 0),
            balls=session.get('balls', 0)
        )
        db.session.add(innings2)
        db.session.flush()
        
        _save_player_stats(innings2.id, session.get('score', {}), True)
        _save_player_stats(innings2.id, session.get('bowlers', {}), False)

        db.session.commit()
        
    except Exception as e:
        db.session.rollback()
        print(f"Error saving match history: {e}")

# IMPORTANT: Functions now rely on admin_id to get the correct LiveScore row
def get_live_score_row(admin_id):
    """Retrieves or creates the LiveScore row linked to the current admin."""
    if not admin_id:
        return None
    
    live = LiveScore.query.filter_by(admin_id=admin_id).first()
    if not live:
        # Create a new LiveScore row for this admin if it doesn't exist
        live = LiveScore(admin_id=admin_id, is_active=False)
        db.session.add(live)
        db.session.commit()
    return live
        
def update_live_score(s, admin_id):
    """Updates the LiveScore database row with the current session data."""
    live = get_live_score_row(admin_id)
    if not live: return # Should not happen if called correctly
    
    live.is_active = True
    live.team1 = s.get('team1')
    live.team2 = s.get('team2')
    live.total_overs = s.get('total_overs')
    live.batting_team = s.get('batting_team')
    live.first_innings_over = s.get('first_innings_over')
    live.team1_score = s.get('team1_score')
    live.target = s.get('target')
    
    live.runs = s.get('runs')
    live.wickets = s.get('wickets')
    live.balls = s.get('balls')
    live.extras = s.get('extras')
    
    live.recent_overs_json = json.dumps(s.get('recent_overs', []))
    live.score_json = json.dumps(s.get('score', {}))
    live.bowlers_json = json.dumps(s.get('bowlers', {}))
    live.current_bowler = s.get('current_bowler')
    live.striker = s.get('striker')
    
    db.session.commit()

def reset_live_score(admin_id):
    """Resets the LiveScore row when a match ends or is cleared."""
    live = get_live_score_row(admin_id)
    if live:
        live.is_active = False
        db.session.commit()

# --- Utility Functions for History Management (Original code) ---
def save_state(s):
    """Saves the essential state for the undo stack."""
    if 'session_history' not in s:
        s['session_history'] = []
    
    state_snapshot = {k: v for k, v in s.items() if k not in ['session_history', 'innings1_stats', 'match_saved']}
    state_snapshot['score'] = copy.deepcopy(s.get('score', {}))
    state_snapshot['bowlers'] = copy.deepcopy(s.get('bowlers', {}))
    
    history_stack = s['session_history']
    history_stack.append(state_snapshot)
    s['session_history'] = history_stack[-10:]

def restore_state(s):
    """Restores the last saved state from the history stack."""
    if s.get('session_history') and len(s['session_history']) > 1:
        s['session_history'].pop()
        previous_state = s['session_history'][-1]

        for key, value in previous_state.items():
            s[key] = value
        
        s.modified = True
        return True
    return False

# --- Authentication Routes ---

# NEW: Registration Route
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        # Check if user already exists
        if User.query.filter_by(username=username).first():
            flash('Username already taken. Please choose a different one.', 'error')
            return render_template('register.html')
        
        # Create new user, storing password in clear text (as per existing User model)
        new_user = User(username=username, password_hash=password)
        
        try:
            db.session.add(new_user)
            db.session.commit()
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            flash(f'An error occurred during registration: {e}', 'error')

    # Note: You must create a 'register.html' template
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        # NOTE: Using clear-text password for this demo.
        user = User.query.filter_by(username=username, password_hash=password).first()
        
        if user:
            session['admin_id'] = user.id
            session['username'] = user.username
            flash(f'Welcome, {user.username}!', 'success')
            return redirect(url_for('index'))
        else:
            flash("Invalid Username or Password", 'error')
            # Removed the redundant 'error' parameter for cleaner flash messaging
            return render_template('login.html') 
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('admin_id', None)
    session.pop('username', None)
    flash("You have been logged out.", 'info')
    return redirect(url_for('login'))


# --- Root Route (Redirects to Login if not authenticated) ---
@app.before_request
def check_authentication():
    # Allow access to login, register, and read-only routes without checking session
    if request.endpoint in ['login', 'register', 'scoreboard_readonly', 'history_user', 'match_detail', 'static']: # ADDED 'register'
        return 
    
    if 'admin_id' not in session:
        return redirect(url_for('login'))

# --- Home/Index Routes (rest of the app is unchanged) ---
@app.route('/')
def home():
    # Redirect to index (match setup) if authenticated
    return redirect(url_for('index'))

@app.route('/index', methods=['GET', 'POST'])
def index():
    admin_id = session.get('admin_id')
    
    # --- CRITICAL FIX: Check for an active match and redirect to scoreboard ---
    if admin_id:
        with app.app_context():
            live_match = LiveScore.query.filter_by(admin_id=admin_id, is_active=True).first()
            if live_match:
                # If a match is active, skip setup and go straight to scoring.
                # This ensures returning from history continues the match.
                return redirect(url_for('scoreboard'))
    # --- END FIX ---
    
    if request.method == 'POST':
        # This POST logic only runs if no match was active and the user submits the new match setup form.
        
        # ... (Clear session data, unchanged) ...
        if 'session_history' in session: del session['session_history']
        if 'innings1_stats' in session: del session['innings1_stats']
        if 'match_saved' in session: del session['match_saved']
            
        # Store form data
        session['team1'] = request.form['team1']
        session['team2'] = request.form['team2']
        session['total_overs'] = int(request.form['total_overs'])
        session['batting_team'] = request.form['batting_team'] 
        
        # Initialize match state
        session['runs'] = 0
        session['wickets'] = 0
        session['balls'] = 0
        session['extras'] = 0
        session['recent_overs'] = []
        session['score'] = {
            'batter1': {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0},
            'batter2': {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0},
        }
        session['bowlers'] = {}
        session['current_bowler'] = ''
        session['striker'] = 'batter1'
        session['awaiting_new_batter'] = False
        session['awaiting_new_bowler'] = True
        session['first_innings_over'] = False 
        session['team1_score'] = 0
        session['team1_wickets'] = 0
        session['target'] = None
        session['wicket_pending'] = False
        session['match_over'] = False 

        save_state(session)
        
        # Initialize the live score database record, linked to admin_id
        with app.app_context():
            update_live_score(session, admin_id) 
            
        return redirect(url_for('scoreboard'))
    
    # Renders match setup form if no match is active.
    return render_template('index.html', username=session.get('username'))

@app.route('/undo', methods=['POST'])
def undo():
    admin_id = session.get('admin_id')
    if restore_state(session):
        if session.get('match_saved'):
            session.pop('match_saved', None)
        
        with app.app_context():
            update_live_score(session, admin_id) 
            
    return redirect(url_for('scoreboard'))

@app.route('/reset_match', methods=['POST'])
def reset_match():
    admin_id = session.get('admin_id')
    session.clear()
    session['admin_id'] = admin_id # Preserve admin status after reset
    
    with app.app_context():
        reset_live_score(admin_id)
    return redirect(url_for('index'))

@app.route('/scoreboard_readonly')
def scoreboard_readonly():
    # Public viewer logic: must include an admin_id filter to show a specific match
    # **FIXED:** Route now requires admin_id, as set in scoreboard.html QR code link
    admin_id = request.args.get('admin_id', type=int) 
    
    if admin_id:
        live = LiveScore.query.filter_by(admin_id=admin_id, is_active=True).first()
    else:
        # Fallback: find any active match if ID is missing (less reliable)
        live = LiveScore.query.filter_by(is_active=True).first()

    # Fetch history list for display on both live and non-active pages
    all_matches = Match.query.order_by(Match.match_date.desc()).all()
    
    if not live or not live.is_active:
        return render_template('no_match_active.html', matches=all_matches) 
    
    # ... (Rest of the logic to pull data from 'live' object remains the same) ...
    try:
        score = json.loads(live.score_json or '{}')
        bowlers = json.loads(live.bowlers_json or '{}')
        recent_overs = json.loads(live.recent_overs_json or '[]')
    except json.JSONDecodeError:
        score = {}
        bowlers = {}
        recent_overs = []

    total_balls = live.balls or 0
    completed_overs = total_balls // 6
    balls_in_current_over = total_balls % 6
    over_display = f"{completed_overs}.{balls_in_current_over}"
    
    valid_balls_for_crr = total_balls - (live.extras or 0)
    crr = round(((live.runs or 0) / (valid_balls_for_crr / 6)) if valid_balls_for_crr > 0 else 0, 2)
    
    target = live.target
    runs_to_win = None
    match_over = False
    result = None

    if live.first_innings_over:
        target = (live.team1_score or 0) + 1
        runs_to_win = target - (live.runs or 0)
        if runs_to_win <= 0: runs_to_win = 0
        
        if (total_balls >= (live.total_overs * 6) or (live.wickets or 0) >= 10 or (live.runs or 0) >= target):
            match_over = True
            if (live.runs or 0) > (live.team1_score or 0):
                result = f"{live.team2} won by {10 - (live.wickets or 0)} wickets"
            elif (live.runs or 0) < (live.team1_score or 0):
                result = f"{live.team1} won by {(live.team1_score or 0) - (live.runs or 0)} runs"
            else: result = "Match Tied!"

    current_bowler_stats = bowlers.get(live.current_bowler, {'name': live.current_bowler, 'balls': 0, 'runs': 0, 'wickets': 0, 'nb': 0, 'wd': 0})

    return render_template('scoreboard_readonly.html',
                       team1=live.team1, team2=live.team2, batting_team=live.batting_team,
                       runs=live.runs, wickets=live.wickets, over_display=over_display, crr=crr,
                       target=target, runs_to_win=runs_to_win,
                       batter1=score.get('batter1', {}), batter2=score.get('batter2', {}),
                       bowler=current_bowler_stats, extras=live.extras, recent_overs=recent_overs,
                       result=result, match_over=match_over, matches=all_matches)

# --- User History List Route ---
@app.route('/history_user')
def history_user():
    all_matches = Match.query.order_by(Match.match_date.desc()).all()
    return render_template('history_user.html', matches=all_matches)

# --- Admin History Routes ---
@app.route('/history')
def match_history():
    admin_id = session.get('admin_id')
    # Filter matches by the logged-in admin
    all_matches = Match.query.filter_by(admin_id=admin_id).order_by(Match.match_date.desc()).all()
    return render_template('history.html', matches=all_matches, username=session.get('username'))

@app.route('/history/<int:match_id>')
def match_detail(match_id):
    match = Match.query.get_or_404(match_id)
    
    # Check if the match belongs to the current admin
    if 'admin_id' in session and match.admin_id != session['admin_id']:
        # Allow viewing if not logged in (public view) or if it's their own match
        pass 

    innings = Innings.query.filter_by(match_id=match_id).all()
    
    stats_by_innings = {}
    for inning in innings:
        stats_by_innings[inning.id] = {
            'innings': inning,
            'batters': PlayerStat.query.filter_by(innings_id=inning.id, is_batter=True).all(),
            'bowlers': PlayerStat.query.filter_by(innings_id=inning.id, is_batter=False).all()
        }
        
    return render_template('match_detail.html', match=match, stats=stats_by_innings)


@app.route('/scoreboard', methods=['GET', 'POST'])
def scoreboard():
    admin_id = session.get('admin_id')
    # Get the LiveScore row specific to this admin
    live = get_live_score_row(admin_id)

    # Load session data from the live score row if the session is clean (i.e., first load or reset)
    if 'team1' not in session and live.is_active:
        try:
            session['team1'] = live.team1
            session['team2'] = live.team2
            session['total_overs'] = live.total_overs
            session['batting_team'] = live.batting_team
            session['runs'] = live.runs
            session['wickets'] = live.wickets
            session['balls'] = live.balls
            session['extras'] = live.extras
            session['recent_overs'] = json.loads(live.recent_overs_json)
            session['score'] = json.loads(live.score_json)
            session['bowlers'] = json.loads(live.bowlers_json)
            session['current_bowler'] = live.current_bowler
            session['striker'] = live.striker
            session['first_innings_over'] = live.first_innings_over
            session['team1_score'] = live.team1_score
            session['target'] = live.target
            session['match_over'] = False 
        except Exception as e:
            print(f"Error loading live data into session: {e}")
            session.clear() # Clear session if loading failed

    # --- Variable Setup (same as before) ---
    score = session.get('score', {'batter1': {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0}, 'batter2': {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0}})
    striker = session.get('striker', 'batter1')
    batter1 = score.get('batter1', {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0})
    batter2 = score.get('batter2', {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0})
    current_bowler = session.get('current_bowler', '')
    bowler = session['bowlers'].get(current_bowler, {'name': current_bowler, 'balls': 0, 'runs': 0, 'wickets': 0, 'nb': 0, 'wd': 0})
    total_overs = session.get('total_overs', 0)
    max_balls = total_overs * 6
    total_balls = session['balls']
    completed_overs = total_balls // 6
    balls_in_current_over = total_balls % 6
    over_display = f"{completed_overs}.{balls_in_current_over}"
    
    valid_balls_for_crr = total_balls - session.get('extras', 0)
    crr = round((session.get('runs', 0) / (valid_balls_for_crr / 6)) if valid_balls_for_crr > 0 else 0, 2)
    
    second_innings = session.get('first_innings_over')
    
    # Initialize result variable outside the 'if' block
    result = session.get('result', None)

    if second_innings:
        target = session.get('team1_score', 0) + 1
        session['target'] = target
        target_reached = session.get('runs', 0) >= target
        all_out = session.get('wickets', 0) >= 10
        match_over = (total_balls >= max_balls) or target_reached or all_out
        runs_to_win = target - session.get('runs', 0)
        if runs_to_win <= 0: runs_to_win = 0
    else:
        all_out = session.get('wickets', 0) >= 10
        match_over = (total_balls >= max_balls) or all_out
        runs_to_win = None 
        session['match_over'] = match_over

    show_batter_name_form = (not batter1['name'] or not batter2['name']) and session.get('balls', 0) == 0
    is_wicket_pending = session.get('wicket_pending', False)
    show_bowler_name_form = session.get('awaiting_new_bowler', False) and not match_over and not all_out and not is_wicket_pending
    show_run_buttons = not match_over and not all_out and not session.get('awaiting_new_bowler') and not session.get('awaiting_new_batter') and not is_wicket_pending
    show_end_innings = not second_innings and match_over
    
    can_undo = len(session.get('session_history', [])) > 1

    if request.method == 'POST':
        # ... (POST handling logic, unchanged, ensuring update_live_score(session, admin_id) is called) ...
        if 'batter1_name' in request.form: 
            save_state(session)
            score['batter1']['name'] = request.form['batter1_name']
            score['batter2']['name'] = request.form['batter2_name']
            session['score'] = score
            session.modified = True 
            with app.app_context(): update_live_score(session, admin_id)
            return redirect(url_for('scoreboard'))
            
        elif 'new_batter' in request.form:
            save_state(session)
            new_name = request.form.get('new_batter')
            if new_name:
                out_batter_key = session['striker'] 
                
                # Reset the statistics for the outgoing batsman in that slot
                score[out_batter_key] = {'name': new_name, 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0}
                
                # The new batsman occupies the slot and takes the strike.
                session['striker'] = out_batter_key
                session['awaiting_new_batter'] = False
                session['score'] = score 
                session.modified = True
                with app.app_context(): update_live_score(session, admin_id)
                return redirect(url_for('scoreboard'))

        elif 'new_bowler' in request.form:
            save_state(session)
            new_bowler = request.form.get('new_bowler')
            if new_bowler:
                session['current_bowler'] = new_bowler
                bowlers_data = session['bowlers']
                if new_bowler not in bowlers_data:
                    bowlers_data[new_bowler] = {'name': new_bowler, 'balls': 0, 'runs': 0, 'wickets': 0, 'nb': 0, 'wd': 0}
                session['bowlers'] = bowlers_data
                session['awaiting_new_bowler'] = False
                session.modified = True 
                current_striker = session.get('striker', 'batter1') 
                session['striker'] = 'batter2' if current_striker == 'batter1' else 'batter1'
                with app.app_context(): update_live_score(session, admin_id)
                return redirect(url_for('scoreboard'))

        elif 'wicket_selection' in request.form:
            save_state(session)
            batter_out_key = request.form['batter_out'] 
            current_striker_key = session['striker']
            non_striker_key = 'batter1' if current_striker_key == 'batter2' else 'batter2'
            
            # 1. Wicket processing
            session['wickets'] += 1
            session['balls'] += 1
            score = session['score']
            bowler = session['bowlers'][session['current_bowler']]
            
            # Record the ball faced by the outgoing batsman (Crucial!)
            score[batter_out_key]['balls'] += 1
            
            # Bowler Stats
            bowler['wickets'] += 1
            bowler['balls'] += 1
            session['recent_overs'].append('W')

            # --- FIX: Ensure the new batsman replaces the outgoing one and takes strike ---
            
            # The new striker slot (session['striker']) MUST be the slot of the batsman who is out.
            session['striker'] = batter_out_key
            
            session['awaiting_new_batter'] = (session['wickets'] < 10)
            session['wicket_pending'] = False
            
            # Check for end of over (New bowler pending)
            if bowler['balls'] > 0 and bowler['balls'] % 6 == 0 and not session.get('match_over'):
                session['awaiting_new_bowler'] = True
                
                # We DO NOT flip strike here. The striker is correctly set to the slot of the incoming batsman (batter_out_key).
                
            session.modified = True
            with app.app_context(): update_live_score(session, admin_id)
            return redirect(url_for('scoreboard'))
        
        elif 'event' in request.form and show_run_buttons:
            event = request.form['event']
            if event == 'W':
                save_state(session) 
                session['wicket_pending'] = True
                session.modified = True
                return redirect(url_for('scoreboard'))

            save_state(session) 
            # Scoring logic (runs, extras, strike rotation) ...
            if event.isdigit():
                runs = int(event)
                session['runs'] += runs
                session['balls'] += 1
                score[striker]['runs'] += runs
                score[striker]['balls'] += 1
                if runs == 4: score[striker]['fours'] += 1
                elif runs == 6: score[striker]['sixes'] += 1
                
                # Strike Rotation on Odd Runs:
                if runs % 2 == 1: 
                    session['striker'] = 'batter2' if striker == 'batter1' else 'batter1'
                    
                bowler['runs'] += runs
                bowler['balls'] += 1
                session['recent_overs'].append(event)
            elif event == 'WD':
                session['runs'] += 1; session['extras'] += 1; bowler['runs'] += 1; bowler['wd'] += 1; session['recent_overs'].append('wd')
            elif event == 'NB':
                session['runs'] += 1; session['extras'] += 1; bowler['runs'] += 1; bowler['nb'] += 1; session['recent_overs'].append('nb')
            
            # End of over logic:
            if bowler['balls'] > 0 and bowler['balls'] % 6 == 0 and not match_over:
                session['awaiting_new_bowler'] = True
                # Strike switches at the end of the over:
                session['striker'] = 'batter2' if striker == 'batter1' else 'batter1'
                
            session['bowlers'][current_bowler] = bowler
            session['score'] = score
            session['match_over'] = match_over
            session.modified = True
            
            with app.app_context(): update_live_score(session, admin_id)
            return redirect(url_for('scoreboard'))
        
        # --- CRITICAL FIX APPLIED HERE ---
        elif 'end_innings' in request.form:
            save_state(session)
            session['innings1_stats'] = {
                'score': copy.deepcopy(session['score']), 'bowlers': copy.deepcopy(session['bowlers']), 'total_balls': session['balls']}
            session['team1_score'] = session['runs']; 
            session['team1_wickets'] = session['wickets']; 
            
            # --- START NEW INNINGS ---
            opposing_team = session['team2'] if session['batting_team'] == session['team1'] else session['team1']
            session['batting_team'] = opposing_team 
            
            # **FIX: Set the flag that triggers 2nd innings logic and target calculation**
            session['first_innings_over'] = True 
            
            # Reset scoring variables for the new innings
            session['runs'] = 0; session['wickets'] = 0; session['balls'] = 0; session['extras'] = 0; 
            session['recent_overs'] = []; 
            session['score'] = {
                'batter1': {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0},
                'batter2': {'name': '', 'runs': 0, 'balls': 0, 'fours': 0, 'sixes': 0},
            }; 
            session['bowlers'] = {}; 
            session['current_bowler'] = ''; 
            session['striker'] = 'batter1';
            session['awaiting_new_batter'] = False; 
            session['awaiting_new_bowler'] = True;
            session['wicket_pending'] = False; 
            session['match_over'] = False
            
            with app.app_context(): update_live_score(session, admin_id)
            return redirect(url_for('scoreboard'))

    # Second innings over, declare result (GET request after match over)
    if second_innings and match_over:
        team1_score = session.get('team1_score', 0); team2_score = session['runs']
        if team2_score > team1_score:
            winner_team = session.get('team2', 'Winning Team'); result = f"{winner_team} won by {10 - session['wickets']} wickets"
        elif team2_score < team1_score:
            winner_team = session.get('team1', 'Winning Team'); result = f"{winner_team} won by {team1_score - team2_score} runs"
        else: result = "Match Tied!"
            
        if not session.get('match_saved') and session.get('innings1_stats'):
            with app.app_context():
                save_match_history(result, admin_id) # Pass admin_id here
                reset_live_score(admin_id) # Reset only this admin's live score
            session['match_saved'] = True
            session['result'] = result
        session['awaiting_new_batter'] = False; session['awaiting_new_bowler'] = False
        session['target'] = session.get('team1_score', 0) + 1
        
    # Regular Scoreboard Display (GET request)
    return render_template('scoreboard.html', 
                           team1=session.get('team1'), team2=session.get('team2'),
                           batting_team=session.get('batting_team'),
                           batter1=batter1, batter2=batter2, bowler=bowler,
                           striker=striker, runs=session.get('runs', 0), match_over=match_over,
                           wickets=session.get('wickets', 0), balls=session.get('balls', 0),
                           extras=session.get('extras', 0), over_display=over_display,
                           crr=crr, recent_overs=session.get('recent_overs', [])[-6:],
                           show_batter_name_form=show_batter_name_form,
                           show_bowler_name_form=show_bowler_name_form,
                           show_run_buttons=show_run_buttons,
                           show_end_innings=show_end_innings,
                           runs_to_win=runs_to_win,
                           target=session.get('target'),
                           can_undo=can_undo,
                           awaiting_new_batter=session.get('awaiting_new_batter', False),
                           wicket_pending=is_wicket_pending,
                           show_result=match_over and session.get('match_saved'),
                           result=session.get('result', None),  # ADDED result here for the template
                           username=session.get('username')) # Pass username

if __name__ == '__main__':
    with app.app_context():
        # Setup initial users for demonstration if they don't exist
        db.create_all()
        # Ensure the pre-populated users still work with the clear-text login
        if not User.query.filter_by(username='admin1').first():
            db.session.add(User(username='admin1', password_hash='pass1'))
        if not User.query.filter_by(username='admin2').first():
            db.session.add(User(username='admin2', password_hash='pass2'))
        db.session.commit()
    app.run(debug=True, host='0.0.0.0')
