"""Decision 106. Immutable seed data shared with migration 0002 and the prompt."""

from sqlalchemy import Connection, text

from budgie.model import Model


class Category(Model):
    slug: str
    group: str
    name: str
    definition: str
    example: str
    spending: bool


def _category(group: str, name: str, definition: str, example: str) -> Category:
    return Category(
        slug=name.lower().replace(" ", "_").replace("-", "_"),
        group=group,
        name=name,
        definition=definition,
        example=example,
        spending=group != "Outside",
    )


CATEGORIES = (
    _category("Housing", "Rent or mortgage", "Payment for the main home", "Example Realty"),
    _category("Housing", "Utilities", "Water, electricity or gas", "Sample Energy"),
    _category("Housing", "Internet and phone", "Broadband and mobile bills", "Mock Mobile"),
    _category(
        "Housing", "Home and furnishings", "Furniture, repairs and household goods", "Sample Sofas"
    ),
    _category("Food", "Groceries", "Food to prepare at home", "Example Grocer"),
    _category("Food", "Eating out", "Prepared meals, drinks and delivery", "Sample Cafe"),
    _category("Transport", "Public transport", "Bus, train and ferry fares", "Example Metro"),
    _category("Transport", "Rideshare and taxi", "Hired rides", "Mock Cabs"),
    _category("Transport", "Fuel", "Vehicle fuel and charging", "Sample Petrol"),
    _category("Transport", "Tolls", "Road and bridge fees", "Example Tunnel"),
    _category("Transport", "Parking", "Short or long stay parking", "Mockford Car Park"),
    _category("Transport", "Car repayments", "Vehicle finance payments", "Example Auto Loans"),
    _category(
        "Transport",
        "Car insurance and registration",
        "Motor cover and registration",
        "Sample Motor Cover",
    ),
    _category("Transport", "Car maintenance", "Servicing and vehicle parts", "Mock Tyres"),
    _category("Health", "Health insurance", "Medical cover premiums", "Example Health Fund"),
    _category("Health", "Medical and pharmacy", "Care and medicines", "Sample Chemist"),
    _category("Health", "Fitness", "Gym and exercise classes", "Example Gym"),
    _category("Lifestyle", "Shopping", "Clothing, electronics and general retail", "Sample Shoes"),
    _category("Lifestyle", "Entertainment", "Shows, cinema and events", "Mockford Cinema"),
    _category(
        "Lifestyle", "Subscriptions", "Recurring access to media or services", "Example Streaming"
    ),
    _category(
        "Lifestyle", "Hobbies and sport", "Leisure supplies and sports clubs", "Example Tennis"
    ),
    _category("Lifestyle", "Travel", "Flights, holidays and accommodation", "Sample Airways"),
    _category("Lifestyle", "Personal care", "Hair, grooming and beauty", "Mock Barber"),
    _category("Lifestyle", "Gifts and donations", "Presents and charity", "Sample Relief"),
    _category("Family", "Childcare and kids", "Childcare and children's supplies", "Mock Nursery"),
    _category("Family", "Pets", "Animal care and supplies", "Example Vet"),
    _category(
        "Financial", "Bank fees and interest", "Bank charges and debit interest", "Overdrawn Fee"
    ),
    _category(
        "Financial",
        "Loan and credit repayments",
        "Non-housing and non-car debt repayments",
        "Sample Credit",
    ),
    _category("Financial", "Tax", "Payments to tax authorities", "Mock Revenue"),
    _category(
        "Financial", "Other insurance", "Insurance except car and health", "Example Life Cover"
    ),
    _category("Financial", "Education", "Tuition and study materials", "Mock College"),
    _category("Other", "Uncategorised", "Spending of unknown purpose", "Unknown purchase"),
    _category("Outside", "Income", "Pay and other income", "Salary Example Works"),
    _category("Outside", "Savings", "Movement to or from confirmed savings", "Holiday Pot"),
    _category("Outside", "Own-account transfer", "Movement between own accounts", "Everyday float"),
    _category("Outside", "Excluded", "Confirmed exception to spending", "One-off settlement"),
)


def seed(connection: Connection, account_id: int) -> None:
    connection.execute(
        text(
            'INSERT INTO categories (account_id, slug, "group", name, definition, '
            "example, spending) "
            "VALUES (:account, :slug, :group, :name, :definition, :example, :spending) "
            "ON CONFLICT DO NOTHING"
        ),
        [dict(account=account_id, **category.model_dump()) for category in CATEGORIES],
    )
    connection.execute(
        text(
            "INSERT INTO merchant_types (account_id,slug,name,definition,status) "
            "VALUES (:account,:slug,:name,:definition,'accepted') ON CONFLICT DO NOTHING"
        ),
        [
            dict(account=account_id, slug=slug, name=name, definition=definition)
            for slug, name, definition in TYPES
        ],
    )


TYPES = (
    ("tea_and_boba", "Tea and boba", "Tea shops and bubble tea"),
    ("food_delivery", "Food delivery", "Services delivering prepared meals"),
    ("fast_food", "Fast food", "Quick-service restaurants"),
)
