from pydantic import BaseModel, Field

class BrowsingHandoffInput(BaseModel):
    query: str = Field(..., description="Поисковый запрос пользователя для просмотра ассортимента")

class OrderHandoffInput(BaseModel):
    product_name: str = Field(..., description="Название товара для оформления заказа")

class ContactHandoffInput(BaseModel):
    full_name: str = Field(..., description="ФИО клиента")
    phone: str = Field(..., description="Номер телефона клиента")
    email: str = Field(..., description="Email клиента")

class AddressHandoffInput(BaseModel):
    address: str = Field(..., description="Адрес доставки: город, улица, дом, кв.")

class PaymentHandoffInput(BaseModel):
    order_id: int = Field(..., description="Идентификатор созданного заказа")
    amount: int = Field(..., description="Сумма к оплате в рублях")
